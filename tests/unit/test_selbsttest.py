import unittest

from onehumanity_os import selbsttest

MOUNTINFO = """\
22 1 254:1 / / rw,relatime shared:1 - ext4 /dev/vda1 rw
40 22 254:1 /home/one/Dateien /home/one/Dateien rw,nosuid,nodev,noexec,relatime shared:20 - ext4 /dev/vda1 rw
41 22 0:50 / /home/one/.cache rw,nosuid,nodev,noexec,relatime shared:21 - tmpfs tmpfs rw,size=262144k,mode=700,uid=1001
42 22 254:1 /home/one/x /home/one/mit\\040leer rw shared:22 - ext4 /dev/vda1 rw
"""

TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0100007F:1E61 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1001        0 1
   1: 00000000:0016 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 2
   2: 0F02000A:0016 0202000A:C350 01 00000000:00000000 00:00000000 00000000     0        0 3
"""


class SelbsttestTest(unittest.TestCase):
    def test_mount_optionen(self):
        mi = selbsttest.mount_options(MOUNTINFO)
        self.assertTrue({"noexec", "nosuid", "nodev"} <= mi["/home/one/Dateien"])
        self.assertTrue({"noexec", "nosuid", "nodev"} <= mi["/home/one/.cache"])
        self.assertNotIn("noexec", mi["/"])
        self.assertIn("/home/one/mit leer", mi)

    def test_lauschende_ports(self):
        self.assertEqual(selbsttest.listening_ports(TCP), {7777, 22})


if __name__ == "__main__":
    unittest.main()
