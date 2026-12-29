import errno
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from orchestration.runtime import forward_log, wait_ready


class ReadinessTests(unittest.TestCase):
    def test_waits_for_extension_capture_and_requested_ports(self):
        with TemporaryDirectory() as folder:
            session = Path(folder)
            http = session / "http.log"
            http.write_text("")
            process = Mock()
            process.poll.return_value = None
            services = {"http": process}
            with self.assertRaisesRegex(ValueError, "HTTP, tcpdump"):
                wait_ready(session, services, set(), timeout=0)
            (session / "boot.pcap").write_bytes(bytes(24))
            with self.assertRaisesRegex(ValueError, "HTTP"):
                wait_ready(session, services, set(), timeout=0)
            with patch("orchestration.runtime.time.sleep", side_effect=lambda _: http.write_text("HTTP ready ('localhost', 80)")):
                wait_ready(session, services, set())
            with patch.object(Path, "read_text", side_effect=["header\n0: 00000000:0043", "HTTP ready "]):
                with self.assertRaisesRegex(ValueError, "dnsmasq"):
                    wait_ready(session, services, {67, 69}, timeout=0)
            process.poll.return_value = 1
            with self.assertRaisesRegex(ValueError, "http.log"):
                wait_ready(session, services, set())


class LogForwardingTests(unittest.TestCase):
    def test_retries_enodata_without_losing_lines(self):
        log = Mock()
        log.name = "dhcp.log"
        log.readline.side_effect = ["first\n", OSError(errno.ENODATA, "No data available"), "second\n", ""]
        stdout, stderr = StringIO(), StringIO()
        with patch("orchestration.runtime.time.sleep") as sleep, redirect_stdout(stdout), redirect_stderr(stderr):
            forward_log(log)
        self.assertEqual(stdout.getvalue(), "first\nsecond\n")
        self.assertIn("dhcp.log", stderr.getvalue())
        self.assertIn("正在重试", stderr.getvalue())
        sleep.assert_called_once_with(.05)

    def test_other_read_errors_are_not_retried(self):
        log = Mock()
        log.readline.side_effect = OSError(errno.EIO, "I/O error")
        with patch("orchestration.runtime.time.sleep") as sleep, self.assertRaises(OSError) as caught:
            forward_log(log)
        self.assertEqual(caught.exception.errno, errno.EIO)
        sleep.assert_not_called()

    def test_persistent_enodata_is_reported(self):
        log = Mock()
        log.name = "dhcp.log"
        log.readline.side_effect = OSError(errno.ENODATA, "No data available")
        with patch("orchestration.runtime.time.sleep") as sleep, redirect_stderr(StringIO()), self.assertRaises(OSError) as caught:
            forward_log(log)
        self.assertEqual(caught.exception.errno, errno.ENODATA)
        self.assertEqual(sleep.call_count, 4)


if __name__ == "__main__":
    unittest.main()
