#!/usr/bin/env python3
"""K5 (PLAN.md 3k): unser cog im System. Als root in der VM (Profil dev), nach vm/deploy.sh.

- Installiert ist unser Paket (+onehumanityN), unverändert (dpkg --verify).
- Pin aus install.sh: kein cog aus Debian-Quellen (-1), apt behält unseres. Nachgewiesen am cog aus trixie und mit
  einer eigenen Paketquelle mit Origin Debian (nur in einem Ordner unter /tmp, das System bleibt unberührt), die ein
  neueres cog 0.19.0-1 anbietet: mit dem Pin bleibt unser cog Kandidat, ohne den Pin (Gegenprobe) wäre es 0.19.0-1.
- cog ist manuell installiert: autoremove nimmt weder cog noch WPE WebKit weg.
- Kein forky mehr: weder Quelle noch Pin noch Paketliste.
"""
import os
import re
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import check, finish, info, sh  # noqa: E402

PIN = "/etc/apt/preferences.d/onehumanity-os-cog"
PIN_TEXT = ("Explanation: One Humanity OS (vm/install.sh, PLAN.md 3k K5): nur unser cog, nie eines aus Debian\n"
            "Package: cog\nPin: release o=Debian\nPin-Priority: -1\n")
FORKY = ("/etc/apt/sources.list.d/onehumanity-os-forky.sources", "/etc/apt/preferences.d/onehumanity-os-forky")


def apt(*args):
    return sh(["env", "LC_ALL=C"] + list(args), timeout=120)


def kandidat(policy):
    m = re.search(r"^\s*Candidate: (\S+)$", policy, re.M)
    return m.group(1) if m else ""


def fremde_quelle(tmp):
    """Flache Paketquelle wie von Debian (Origin Debian, trixie) mit einem leeren Paket cog 0.19.0-1 (nur für
    apt-cache und Simulation)."""
    bau = os.path.join(tmp, "bau")
    os.makedirs(os.path.join(bau, "DEBIAN"))
    arch = sh(["dpkg", "--print-architecture"])[1].strip()
    with open(os.path.join(bau, "DEBIAN", "control"), "w") as f:
        f.write("Package: cog\nVersion: 0.19.0-1\nArchitecture: %s\nMaintainer: Test <test@onehumanity.invalid>\n"
                "Description: nur Test (tests/vm/test_cog_paket.py)\n" % arch)
    repo = os.path.join(tmp, "repo")
    os.makedirs(repo)
    sh(["dpkg-deb", "--build", "--root-owner-group", bau, os.path.join(repo, "cog_0.19.0-1_%s.deb" % arch)],
       check_rc=True)
    sh(["sh", "-c", "cd \"$1\" && apt-ftparchive packages . > Packages && apt-ftparchive "
        "-o APT::FTPArchive::Release::Origin=Debian -o APT::FTPArchive::Release::Label=Debian "
        "-o APT::FTPArchive::Release::Suite=stable -o APT::FTPArchive::Release::Codename=trixie release . > Release",
        "sh", repo], check_rc=True)
    os.makedirs(os.path.join(tmp, "teile"))
    os.makedirs(os.path.join(tmp, "lists", "partial"))
    os.makedirs(os.path.join(tmp, "cache", "archives", "partial"))
    with open(os.path.join(tmp, "sources.list"), "w") as f:
        f.write("deb [trusted=yes] file:%s ./\n" % repo)
    for d, _, dateien in os.walk(tmp):
        os.chmod(d, 0o755)
        for n in dateien:
            os.chmod(os.path.join(d, n), 0o644)
    # Nur diese Quelle (plus dpkg-Status und die Pins in /etc/apt/preferences.d), Listen und Cache im Ordner
    return ["-o", "Dir::Etc::SourceList=" + os.path.join(tmp, "sources.list"),
            "-o", "Dir::Etc::SourceParts=" + os.path.join(tmp, "teile"),
            "-o", "Dir::State::Lists=" + os.path.join(tmp, "lists"),
            "-o", "Dir::Cache=" + os.path.join(tmp, "cache")]


def main():
    print("K5 – unser cog im System")
    rc, version, _ = sh(["dpkg-query", "-W", "-f", "${db:Status-Abbrev}${Version}", "cog"])
    m = re.fullmatch(r"ii (\d+\.\d+\.\d+-\d+\+onehumanity(\d+))", version)
    check("installiert: unser cog (+onehumanityN, ab 4)", m and int(m.group(2)) >= 4, version)
    version = m.group(1) if m else version
    rc, out, err = sh(["dpkg", "--verify", "cog"])
    check("dpkg --verify cog: alle Dateien wie im Paket", rc == 0 and out.strip() == "", (rc, out, err))

    st, text = None, ""
    if os.path.exists(PIN):
        st = os.stat(PIN)
        with open(PIN) as f:
            text = f.read()
    check("Pin aus install.sh (root, 0644)", st and st.st_uid == 0 and st.st_mode & 0o777 == 0o644
          and text == PIN_TEXT, text)
    rc, policy, err = apt("apt-cache", "policy", "cog")
    check("apt-cache policy: Kandidat = installiert = unser cog", kandidat(policy) == version
          and re.search(r"^\s*Installed: %s$" % re.escape(version), policy, re.M), policy)
    check("Debians cog aus trixie gesperrt (Priorität -1)", re.search(r"^\s+0\.18\.4-1\+b1 -1$", policy, re.M),
          policy)
    rc, out, err = sh(["apt-mark", "showmanual", "cog"])
    check("cog manuell installiert", out.strip() == "cog", (out, err))
    rc, out, err = apt("apt-get", "-s", "-o", "Debug::NoLocking=1", "autoremove")
    check("apt-get -s autoremove nimmt weder cog noch WPE WebKit weg", rc == 0 and not re.search(
        r"^Remv (cog|libwpewebkit-2\.0-1|libwpe-1\.0-1|libwpebackend-fdo-1\.0-1) ", out, re.M), (rc, out[-400:]))
    rc, out, err = apt("apt-get", "-s", "-o", "Debug::NoLocking=1", "dist-upgrade")
    check("apt-get -s dist-upgrade fasst cog nicht an", rc == 0 and not re.search(r"^(Inst|Remv|Conf) cog ", out,
                                                                                    re.M), (rc, out[-400:], err))

    tmp = tempfile.mkdtemp(prefix="k5-quelle-")
    try:
        opt = fremde_quelle(tmp)
        rc, out, err = apt("apt-get", *opt, "-o", "Debug::NoLocking=1", "update")
        check("eigene Quelle mit cog 0.19.0-1 gelesen", rc == 0, (rc, out[-300:], err[-300:]))
        rc, policy, err = apt("apt-cache", *opt, "policy", "cog")
        check("neueres cog 0.19.0-1 aus der Quelle mit Origin Debian: gesperrt (-1)",
              re.search(r"^\s+0\.19\.0-1 -1$", policy, re.M) and re.search(r"^\s+500 file:.* Packages$", policy,
                                                                              re.M), policy)
        check("... Kandidat bleibt unser cog (Pin)", kandidat(policy) == version, policy)
        rc, out, err = apt("apt-get", *opt, "-o", "Debug::NoLocking=1", "-s", "dist-upgrade")
        check("... apt-get -s dist-upgrade installiert es nicht", rc == 0 and "Inst cog " not in out,
              (rc, out[-400:], err))
        rc, policy, err = apt("apt-cache", *opt, "-o", "Dir::Etc::PreferencesParts=" + os.path.join(tmp, "teile"),
                              "policy", "cog")
        check("Gegenprobe ohne den Pin: Kandidat wäre 0.19.0-1", kandidat(policy) == "0.19.0-1", policy)
        rc, out, err = apt("apt-get", *opt, "-o", "Dir::Etc::PreferencesParts=" + os.path.join(tmp, "teile"),
                           "-o", "Debug::NoLocking=1", "-s", "dist-upgrade")
        check("... und dist-upgrade nähme es", re.search(r"^Inst cog \[%s\] \(0\.19\.0-1 " % re.escape(version),
                                                         out, re.M), (rc, out[-400:], err))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rc, policy, err = apt("apt-cache", "policy", "cog")
    check("System unberührt: Kandidat weiter unser cog, keine Spur der Testquelle",
          kandidat(policy) == version and "k5-quelle" not in policy, policy)

    for pfad in FORKY:
        check("kein forky mehr: %s fehlt" % pfad, not os.path.exists(pfad))
    listen = [n for n in os.listdir("/var/lib/apt/lists") if "forky" in n]
    check("keine forky-Paketliste unter /var/lib/apt/lists", not listen, listen)
    rc, out, err = apt("apt-cache", "policy")
    check("apt kennt keine forky-Quelle", rc == 0 and "forky" not in out, out[-400:])
    info("Quellen: " + ", ".join(sorted(set(re.findall(r"\b(trixie[a-z-]*)/main", out)))))
    finish()


if __name__ == "__main__":
    main()
