import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from s1_port import configure, lease


class ArenaPorts(unittest.TestCase):
    def test_independent_workers_and_cross_process_exclusion(self):
        with tempfile.TemporaryDirectory() as directory:
            with lease(directory, 62) as port:
                with lease(directory, 63) as other:
                    self.assertNotEqual(port, other)
                for worker, requested in [(62, 0), (63, port)]:
                    code = (
                        "from s1_port import lease\n"
                        "try:\n"
                        f"    with lease({directory!r}, {worker}, {requested}): pass\n"
                        "except OSError:\n"
                        "    raise SystemExit(0)\n"
                        "raise SystemExit(1)"
                    )
                    subprocess.run([sys.executable, "-B", "-c", code],
                                   cwd=Path(__file__).parent, check=True)
            with lease(directory, 62, port) as reused:
                self.assertEqual(port, reused)

    def test_occupied_port(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen()
            with self.assertRaises(OSError):
                with lease(directory, 64, sock.getsockname()[1]):
                    pass

    def test_local_only_and_unambiguous_config(self):
        config = 'BindIP = "127.0.0.1"\nWorldServerPort = 18162\n'
        self.assertEqual(configure(config, 40731), config.replace("18162", "40731"))
        for invalid in (config + config, config.replace("127.0.0.1", "0.0.0.0"),
                        config.splitlines()[0], config + "WorldServerPort = 5555"):
            with self.assertRaises(ValueError):
                configure(invalid, 40731)
        for port in (0, 1023, 65536):
            with self.assertRaises(ValueError):
                configure(config, port)


if __name__ == "__main__":
    unittest.main()
