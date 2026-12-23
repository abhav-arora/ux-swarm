import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

import persona_agent as agent
from ux_swarm.users import load_users, distribute_users


class TestAgent(unittest.TestCase):
    def test_providers_and_loader(self):
        data = {"personas": [
            dict(label="Reader", description="Checks dates using only keyboard shortcuts and headings.", screen_reader=True),
            dict(label="Visitor", description="Scans upcoming events and leaves if the date is missing.", screen_reader=False)]}
        raw = json.dumps(data)
        responses = {
            "ollama": {"message": {"content": raw}},
            "openai": {"choices": [{"message": {"content": raw}}]},
            "anthropic": {"content": [{"type": "tool_use", "name": "save_personas", "input": data}]}}
        for provider, response in responses.items():
            with self.subTest(provider=provider), patch.dict(agent.os.environ, {provider.upper()+"_API_KEY":"dummy"}), patch.object(agent,"post",return_value=response), TemporaryDirectory() as folder:
                users = agent.generate("Find workshop", 2, provider, "test")
                path = Path(folder)/"users.json"
                agent.save(users, path, False)
                with patch("ux_swarm.users.USERS_JSON",path):
                    self.assertEqual(distribute_users(load_users(),2),users)
                self.assertEqual(users[0].accessibility,"screen_reader")
                with self.assertRaises(ValueError):
                    agent.save(users, path, False)

    def test_bad_output(self):
        with patch.object(agent, "complete",return_value="{}") as mock:
            with self.assertRaises(ValueError):
                agent.generate("test", 2, "ollama", "test")
            self.assertEqual(mock.call_count, 2)
