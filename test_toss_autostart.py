import plistlib
import tempfile
import unittest
from pathlib import Path
import install_toss_autostart as installer

class InstallerTest(unittest.TestCase):
    def test_launch_agent_has_no_credentials_and_starts_on_login(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root)
            installed, agent, stdout, stderr = installer.paths(home)
            source = home / "source.py"
            source.write_text("print('server')\n")
            python = "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3"
            installer.prepare_files(source, installed, agent, stdout, stderr, python)
            self.assertEqual(installed.read_text(), source.read_text())
            data = plistlib.loads(agent.read_bytes())
            self.assertEqual(data["ProgramArguments"], [python,"-u",str(installed),"--background"])
            self.assertTrue(data["RunAtLoad"])
            self.assertEqual(data["KeepAlive"], {"SuccessfulExit":False})
            self.assertNotIn("client_secret", agent.read_text())
            self.assertEqual(agent.stat().st_mode & 0o777, 0o600)
            self.assertEqual(stdout.stat().st_mode & 0o777, 0o600)

if __name__ == "__main__":
    unittest.main()
