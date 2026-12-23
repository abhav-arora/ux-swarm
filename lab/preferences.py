"""Dashboard defaults and write-only credentials, separate from all run artifacts."""
import ctypes
import os
import re
import threading
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from .contracts import Settings
from .provider import PRESETS, Client, Denied, probe

Provider = Literal["deterministic", "ollama", "openai", "anthropic"]
Cloud = Literal["openai", "anthropic"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid",strict=True,str_strip_whitespace=True)


class Defaults(Strict):
    provider: Provider | Literal["auto"] = "auto"
    ollama: str = Field(default="qwen3:4b",min_length=1,max_length=110,pattern=r"^[\w./:-]+$")
    openai: str = "gpt-5.4-mini"
    anthropic: str = "claude-haiku-4-5-20251001"
    budget_usd: float = Field(default=5.0,gt=0,allow_inf_nan=False)
    steps: int = Field(default=15,ge=1,le=30)
    sessions: int = Field(default=16,ge=1,le=50)

    def validate_models(self):
        if "cloud" in self.ollama.lower() or self.ollama.startswith("sk-"):
            raise Denied("Enter the name of a local Ollama model.")
        for provider in PRESETS:
            if getattr(self,provider) not in PRESETS[provider]:
                raise Denied("Select a supported cloud model.")


class Update(Strict):
    defaults: Defaults
    api_key: SecretStr | None = None
    remember: bool = False


class Lookup(Strict):
    provider: Cloud
    model: str
    api_key: SecretStr | None = None


class Forget(Strict):
    provider: Cloud


class Launch(Strict):
    target: str = Field(min_length=1,max_length=2048)
    provider: Provider
    model: str
    steps: int = Field(ge=1,le=30)
    sessions: int = Field(ge=1,le=50)
    budget_usd: float = Field(default=0,ge=0,allow_inf_nan=False)
    allow_paid: bool = False


def _protect(data: bytes, decrypt=False):
    """Use Windows DPAPI with the current user's scope. Never fall back to plaintext."""
    if os.name != "nt":
        raise Denied("Remembering keys requires Windows. Use a session key or an environment variable.")

    class Blob(ctypes.Structure):
        _fields_ = [("size",ctypes.c_uint32),("p",ctypes.c_void_p)]

    api = ctypes.WinDLL("crypt32",use_last_error=True)
    transform = api.CryptUnprotectData if decrypt else api.CryptProtectData
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data),ctypes.addressof(buf))
    output = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN. No machine-wide access.
    if not transform(ctypes.byref(source),None,None,None,None,1,ctypes.byref(output)):
        raise Denied("Windows key protection is unavailable. Use a session key instead.")
    try:
        return ctypes.string_at(output.p,output.size)
    finally:
        ctypes.memset(output.p,0,output.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.p))


def _write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_bytes(data)
    temp.replace(path)


def _key(value):
    key = value.strip()
    if not re.fullmatch(r"[\x21-\x7E]{8,1024}",key):
        raise Denied("Use a valid API key without internal spaces.")
    return key


class Preferences:
    def __init__(self, directory, vault=None):
        self.path = Path(directory)/"dashboard.json"
        self.vault = Path(vault or os.getenv("LOCALAPPDATA") or Path.home()/".config")/"UXSwarmLab"
        self.lock = threading.RLock()
        self.session = {}
        # Read only the checkout's file. Do not export API keys to Chrome or child processes.
        env_file = self.path.parent.parent / ".env"
        self.env = dotenv_values(env_file, encoding="utf-8-sig", interpolate=False) if env_file.is_file() else {}
        self.preference = self.setting("SWARM_PROVIDER", "auto").lower()
        if self.preference not in ("auto", "ollama", "openai", "anthropic"):
            raise Denied("SWARM_PROVIDER must be auto, ollama, openai or anthropic.")
        try:
            self.defaults = Defaults.model_validate_json(self.path.read_bytes())
            self.defaults.validate_models()
        except (OSError,ValidationError,Denied):
            self.defaults = Defaults(ollama=self.setting("OLLAMA_MODEL", "qwen3:4b"))
            self.defaults.validate_models()

    def setting(self, name, default=""):
        return os.getenv(name, "").strip() or (self.env.get(name) or "").strip() or default

    def resolve(self, choice):
        """Choose before launching. Never silently switch a running or refused paid request."""
        if choice == "auto":
            choice = self.preference
        if choice == "auto":
            return next((p for p in ("openai","anthropic") if self.source(p) != "missing"), "ollama")
        if choice in PRESETS and self.source(choice) == "missing":
            return "ollama"
        return choice

    def _path(self, provider):
        if provider not in PRESETS:
            raise Denied("Unknown key provider.")
        return self.vault/(provider+".dpapi")

    def source(self, provider):
        if provider in self.session:
            return "session"
        if self._path(provider).is_file():
            return "windows"
        if os.getenv(provider.upper()+"_API_KEY","").strip():
            return "environment"
        if self.setting(provider.upper()+"_API_KEY"):
            return "dotenv"
        return "missing"

    def secret(self, provider):
        source = self.source(provider)
        if source=="session":
            return self.session[provider]
        if source=="windows":
            return _key(_protect(self._path(provider).read_bytes(),decrypt=True).decode("ascii"))
        if source in ("environment", "dotenv"):
            return _key(self.setting(provider.upper()+"_API_KEY"))
        raise Denied("Add the provider key in Settings before running a cloud test.")

    def public(self):
        with self.lock:
            return dict(defaults=self.defaults.model_dump(),models=PRESETS,windows=os.name=="nt",
                        auto=self.resolve("auto"), effective=self.resolve(self.defaults.provider),
                        keys={p:self.source(p) for p in PRESETS})

    def update(self, payload):
        update = Update.model_validate(payload)
        values = update.defaults
        values.validate_models()
        provider = values.provider
        with self.lock:
            if update.api_key is not None:
                path = self._path(provider)
                key = _key(update.api_key.get_secret_value())
                if update.remember:
                    _write(path,_protect(key.encode("ascii")))
                    self.session.pop(provider,None)
                else:
                    # A temporary override does not overwrite a previously saved key.
                    self.session[provider] = key
            _write(self.path,values.model_dump_json(indent=2).encode())
            self.defaults = values
            return self.public()

    def forget(self,payload):
        provider = Forget.model_validate(payload).provider
        with self.lock:
            self._path(provider).unlink(missing_ok=True)
            self.session.pop(provider,None)
            return self.public()

    def check(self,payload):
        request = Lookup.model_validate(payload)
        with self.lock:
            key = (_key(request.api_key.get_secret_value()) if request.api_key is not None
                   else self.secret(request.provider))
        probe(request.provider,request.model,key)
        return {"verified":True}

    def prepare(self,payload):
        request = Launch.model_validate(payload)
        info = request.model_dump(exclude={"allow_paid"})
        provider = request.provider
        with self.lock:
            if self.resolve(provider) == "ollama" and provider in PRESETS:
                # No provider credentials. Discard all paid fields, including the remote model.
                info.update(provider="ollama",model=self.defaults.ollama,budget_usd=0.0)
                settings = Settings(**info)
                return settings, Client(settings)
            if provider in PRESETS:
                if not request.allow_paid or request.budget_usd <= 0:
                    raise Denied("Confirm cloud use and select a positive budget for this run.")
                if (request.model != getattr(self.defaults,provider)
                        or request.model not in PRESETS[provider]
                        or request.budget_usd > self.defaults.budget_usd):
                    raise Denied("Provider settings changed. Reload the page to review the model and budget.")
                settings = Settings(**info)
                client = Client(settings,api_key=self.secret(provider),
                                price=PRESETS[provider][request.model])
                client.reserve(512,dry_run=True)
                return settings,client
            if request.allow_paid or request.budget_usd:
                raise Denied("Local runs do not accept a cloud budget.")
            if provider=="ollama" and request.model != self.defaults.ollama:
                raise Denied("Save your local model in Settings first.")
            if provider=="deterministic":
                info["model"]="scripted-v1"
            settings = Settings(**info)
            return settings,Client(settings)
