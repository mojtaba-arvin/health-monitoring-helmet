import os
import unittest
from unittest.mock import patch
from tools.worker_runtime import OrchestratorError, worker_command

class WorkerRuntimeTests(unittest.TestCase):
    def test_worker_command_requires_configured_runtime(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": ""}):
            with self.assertRaises(OrchestratorError):
                worker_command()
    def test_worker_command_parses_argv(self):
        with patch.dict(os.environ, {"HELMET_AGENT_COMMAND": "agent-runner --isolated"}):
            self.assertEqual(worker_command(), ["agent-runner", "--isolated"])

if __name__=="__main__": unittest.main()
