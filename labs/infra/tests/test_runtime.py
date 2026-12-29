import errno
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import unittest
from unittest.mock import Mock, patch

from runtime import forward_log


class LogForwardingTests(unittest.TestCase):
    def test_retries_enodata_without_losing_lines(self):
        log = Mock()
        log.name = "dhcp.log"
        log.readline.side_effect = ["first\n", OSError(errno.ENODATA, "No data available"), "second\n", ""]
        stdout, stderr = StringIO(), StringIO()
        with patch("runtime.time.sleep") as sleep, redirect_stdout(stdout), redirect_stderr(stderr):
            forward_log(log)
        self.assertEqual(stdout.getvalue(), "first\nsecond\n")
        self.assertIn("dhcp.log", stderr.getvalue())
        self.assertIn("正在重试", stderr.getvalue())
        sleep.assert_called_once_with(.05)

    def test_other_read_errors_are_not_retried(self):
        log = Mock()
        log.readline.side_effect = OSError(errno.EIO, "I/O error")
        with patch("runtime.time.sleep") as sleep, self.assertRaises(OSError) as caught:
            forward_log(log)
        self.assertEqual(caught.exception.errno, errno.EIO)
        sleep.assert_not_called()

    def test_persistent_enodata_is_reported(self):
        log = Mock()
        log.name = "dhcp.log"
        log.readline.side_effect = OSError(errno.ENODATA, "No data available")
        with patch("runtime.time.sleep") as sleep, redirect_stderr(StringIO()), self.assertRaises(OSError) as caught:
            forward_log(log)
        self.assertEqual(caught.exception.errno, errno.ENODATA)
        self.assertEqual(sleep.call_count, 4)


if __name__ == "__main__":
    unittest.main()
