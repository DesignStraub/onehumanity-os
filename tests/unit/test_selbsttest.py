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

    def test_mem_total(self):
        self.assertEqual(selbsttest.mem_total("MemTotal:        4006880 kB\nMemFree: 1 kB\n"), 4006880 * 1024)
        for kaputt in ("", "MemTotal: viel kB", "MemTotal: 12 MB", "MemFree: 5 kB"):
            self.assertEqual(selbsttest.mem_total(kaputt), 0, kaputt)

    def test_swaps(self):
        text = ("Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"
                "/dev/zram0                              partition\t4005884\t\t0\t\t100\n"
                "/swapfile                               file\t\t1048572\t\t0\t\t-2\n")
        self.assertEqual(selbsttest.swaps(text), [("/dev/zram0", 4005884), ("/swapfile", 1048572)])
        self.assertEqual(selbsttest.swaps("Filename\tType\tSize\tUsed\tPriority\n"), [])   # keine Auslagerung
        self.assertEqual(selbsttest.swaps(""), [])
        self.assertEqual(selbsttest.swaps("Filename x\n/dev/zram0 partition kaputt 0 100\n"), [])

    def test_run_gross_genug(self):
        ram = 4006880 * 1024
        self.assertFalse(selbsttest.run_gross_genug(400688 * 1024, ram))     # Debian: 10 % (Befund vom 6.12.)
        self.assertTrue(selbsttest.run_gross_genug(ram // 2, ram))           # install.sh: 50 %
        self.assertFalse(selbsttest.run_gross_genug(ram, 0))                 # RAM unbekannt: nicht bestanden

    def test_cog_stufe(self):
        self.assertEqual(selbsttest.cog_stufe("0.18.5-1+onehumanity4"), 4)
        self.assertEqual(selbsttest.cog_stufe("0.18.5-1+onehumanity12"), 12)
        for anderes in ("0.18.5-1+b1", "0.18.4-1+b1", "", None, "0.18.5-1+onehumanity", "0.18.5-1+onehumanity4~x",
                        "0.18.5-1+onehumanity4\n", "0.18.5-1+onehumanity٤"):
            self.assertEqual(selbsttest.cog_stufe(anderes), 0, anderes)

    def test_apt_policy(self):
        text = ("cog:\n  Installed: 0.18.5-1+onehumanity4\n  Candidate: 0.18.5-1+onehumanity4\n  Version table:\n"
                " *** 0.18.5-1+onehumanity4 1001\n        100 /var/lib/dpkg/status\n")
        self.assertEqual(selbsttest.apt_policy(text), ("0.18.5-1+onehumanity4", "0.18.5-1+onehumanity4"))
        self.assertEqual(selbsttest.apt_policy("cog:\n  Installed: (none)\n  Candidate: 0.18.4-1+b1\n"),
                         ("(none)", "0.18.4-1+b1"))
        self.assertEqual(selbsttest.apt_policy(""), ("", ""))
        self.assertEqual(selbsttest.apt_policy("N: Unable to locate package cog\n"), ("", ""))

    def test_lauschende_ports(self):
        self.assertEqual(selbsttest.listening_ports(TCP), {7777, 22})

    def test_fs_merkmale(self):
        # Auszug aus "tune2fs -l /dev/vda1" (LC_ALL=C) der Test-VM nach H3
        text = ("tune2fs 1.47.2 (1-Jan-2025)\nFilesystem volume name:   <none>\n"
                "Filesystem features:      has_journal ext_attr resize_inode dir_index filetype needs_recovery "
                "extent 64bit flex_bg encrypt sparse_super large_file huge_file dir_nlink extra_isize metadata_csum\n"
                "Filesystem flags:         signed_directory_hash\n")
        m = selbsttest.fs_merkmale(text)
        self.assertIn("encrypt", m)
        self.assertIn("metadata_csum", m)
        self.assertEqual(selbsttest.fs_merkmale("kaputt"), set())
        self.assertNotIn("encrypt", selbsttest.fs_merkmale(text.replace(" encrypt", "")))

    def test_speicher_ist_nie_ausfuehrbar(self):
        self.assertIn("/var/lib/onehumanity-os/speicher", selbsttest.WRITABLE)
        self.assertEqual(selbsttest.WRITABLE_WENN_DA, ("/home/one/.var",))       # Daten der Desktop-Programme (3i S2)


if __name__ == "__main__":
    unittest.main()
