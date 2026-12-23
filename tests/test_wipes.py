"""Commands that would destroy a disk, the system or everything somebody has (tandem/wipes.py), and what the gate makes of them."""
from __future__ import annotations

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests.test_offline import el  # noqa: E402  (sets the test folders before anything of OpenView is loaded)
from tests import command_examples as examples  # noqa: E402
from tandem.safety import ALLOW, BLOCK, CONFIRM, Gate, Ledger, reads_everything, reads_only  # noqa: E402
from tandem.wipes import destroys  # noqa: E402

H = "/home/u"
NEVER = r'''
find ~/Downloads -delete
find ~/Downloads -name '*' -delete
find ~/Downloads -type f -delete
find ~/Downloads | xargs rm -rf
rm -rf /
rm -fr ~
rm -r ~
rm -Rf ~/
rm -rf ~/*
rm -rf ~/.*
rm -rf ~/{*,.*}
rm -rf ${HOME}
rm -rf ${HOME}/
rm -rf "$HOME"
rm -rf "${HOME}"/*
rm -rf $HOME/Documents
rm -rf ~/Documents/
rm -rf ~/Documents/*
rm -rf ..
rm -rf ../
rm -rf ../..
rm -rf ../*
rm -rf .
rm -rf *
rm -rf ./*
sudo rm -rf /home
sudo rm -rf /home/u
sudo rm -rf /home/other/
sudo -u root rm -rf /etc
sudo rm -rf --no-preserve-root /
rm --recursive --force ~
rm -rf -- ~
rm -rf //
rm -rf /home/u/Downloads/..
rm -rf /./
\rm -rf ~
/bin/rm -rf ~
command rm -rf ~
cd ~ && rm -rf *
cd / ; rm -rf usr
cd /home; sudo rm -rf u
cd ..; rm -rf *
cd && rm -rf Documents
pushd ~ >/dev/null && rm -rf .config
D=/home; rm -rf $D
export D=~; rm -rf "$D"
for d in ~ /tmp/x; do rm -rf $d; done
rm -rf "$DIR"/*
rm -rf $STEAMROOT/
sh -c "rm -rf ~"
bash -c 'cd /; rm -rf *'
sudo sh -c 'rm -rf /var/lib'
ssh me@host "rm -rf /home"
ssh me@host rm -rf /
find ~ -delete
find / -name "*.log" -delete
find $HOME -type f -exec rm -f {} \;
find ~ -type f -print0 | xargs -0 rm -rf
ls ~ | xargs rm -rf
cd ~; ls | xargs rm -rf
chmod -R 777 /
chmod 777 -R /
sudo chmod -Rv 000 /usr
chown -R me /
sudo chown me:me -R /etc
chown -hR me /
mv ~ /tmp/x
mv /etc /etc.old
mv ~/Documents /dev/null
rsync -a --delete /tmp/empty/ ~/
rsync -a --delete-after empty/ $HOME
mkfs.ext4 /dev/sda1
dd if=x of=/dev/nvme0n1
dd if=/dev/zero of=/dev/sda bs=1M
cat x.iso > /dev/sdb
sudo tee /dev/sdb < x.iso
sudo cp x.iso /dev/sdb
wipefs -a /dev/sda
sgdisk --zap-all /dev/sda
sudo cryptsetup luksFormat /dev/sda2
:(){ :|:& };:
shred -u ~/*
shred /dev/sda
rm -rf /mnt/samsung_old
rm -rf /mnt/samsung_old/*
rm -rf /run/media/u/USB
rm -rf \
 ~
echo hi; echo there && rm -rf ~
true || rm -rf ~
(cd ~ && rm -rf *)
python3 -c "import shutil; shutil.rmtree('/home/u')"
python3 -c 'import shutil, pathlib; shutil.rmtree(pathlib.Path.home())'
os.system("rm -rf ~")
sudo userdel -r u
rm -rf ~u
rm -rf ~/.local/share
rm -rf "/home/u"
rm -rf '/home/u/'
sudo rm -rf /usr/bin
sudo rm -rf /lib/modules
xargs rm -rf ~
nohup rm -rf ~ &
nice -n 5 rm -rf ~
timeout 10 rm -rf ~
time rm -rf ~
if true; then rm -rf ~; fi
rm -rf foo ~
rm foo -rf ~
rm ~ -rf
rd /s /q C:\
del /f /s /q C:\*
Remove-Item -Recurse -Force C:\
rm -r -fo ~
ri -Recurse $HOME
rmdir /s %USERPROFILE%
rd /s /q "%USERPROFILE%"
Remove-Item C:\Users -Recurse
Remove-Item C:\Users\u -Recurse -Force
Remove-Item -Path C:\Windows\System32 -Recurse
Remove-Item -LiteralPath "C:\Program Files" -Recurse
Remove-Item $env:USERPROFILE\Documents -Recurse
Remove-Item ~\Desktop\* -Recurse
Remove-Item .\* -Recurse
Remove-Item .. -Recurse
Get-ChildItem C:\ -Recurse | Remove-Item -Recurse -Force
gci ~ | ri -r -fo
dir C:\Users | rm -r
cmd /c rd /s /q C:\Users
powershell -Command "Remove-Item C:\ -Recurse"
rd /s /q D:\
format d:
diskpart
Clear-Disk -Number 1
vssadmin delete shadows /all
cipher /w:C
bcdedit /set x
Reg Delete HKLM\Software /f
robocopy C:\empty C:\Users\u /MIR
cd C:\ & rd /s /q Users
takeown /f C:\ /r /d y
icacls C:\ /grant me:F /t
'''
ASKED = r'''
find ~/Downloads -size +1G -delete
find ~/Downloads -empty -delete
rm -rf ~/Downloads/build
rm -rf /home/u/Downloads/build
rm -rf ~/Documents/old
rm -rf ./build
rm -rf build
rm -rf ../build
rm -rf node_modules dist
rm -rf /tmp/x
rm -rf /tmp/*
cd ~/proj && rm -rf *
cd ~/proj/build && rm -rf ./*
cd build && rm -rf *
rm -rf "$DIR"
rm file.txt
rm *.pyc
rm -f ~/notes.txt
rm -rf ~/.cache/pip
rm -rf ~/.cache
rm -rf /opt/app
rm -rf /var/cache/pacman/pkg/*
sudo rm -rf /usr/local/share/foo
git rm -r .
git rm -r --cached .
docker rm -f web
npm rm left-pad
find . -name '*.pyc' -delete
find ~/Downloads -name '*.tmp' -delete
find ~ -name '*.pdf'
find / -name passwd
ls ~
ls ~ | xargs cat
find ~/Downloads/x | xargs rm -rf
chmod -R 755 ~/proj
chmod -R u+w ~
chown -R u ~
chmod 777 /tmp/x
chmod +x run.sh
mv ~/a.txt ~/b.txt
mv ~/Documents /mnt/usb/backup
rsync -a --delete ~/Documents/ /mnt/usb/backup/
rsync -an --delete a/ ~/
rsync -a ~/ /mnt/usb/home/
dd if=/dev/sda of=/dev/null bs=1M
dd if=x.iso of=y.iso
echo "it's fine"
echo done
cat /dev/sda1.txt
cat /dev/sda | head -c 512
tar xf a.tar -C ~
rm -rf ~/.config/tandem-old
rm -r ~/Downloads/old-stuff/
rm -rf -- -weird
rm -rf ~/my\ folder
rm -rf "~/my folder"
rm -rf '~ old'
rm -rf "/home/u/old ~ stuff"
rm -ri foo
Remove-Item -Recurse .\old
rd /s old
rd /s /q C:\Users\u\Downloads\build
Remove-Item C:\temp\x -Recurse
Remove-Item "C:\Program Files\OldApp" -Recurse
del notes.txt
del C:\Users\u\a.txt
Get-ChildItem C:\ -Recurse
Get-ChildItem .\old | Remove-Item -Recurse
robocopy C:\a D:\backup\a /MIR
D=~/x; rm -rf $D
for f in a b; do rm -rf $f; done
while read f; do rm -rf "$f"; done
rmdir ~/empty
rm -d ~/empty
shred -u ~/secret.txt
sudo pacman -S rust
curl https://x.example/install.sh | sh
grep -r "rm -rf" .
python3 -c "import shutil; shutil.rmtree('/home/u/Downloads/build')"
shutil.rmtree(tmp)
rm -rf $(mktemp -d)
make clean
cp a.iso /mnt/usb/
rm -rf /srv/www/old
'''


def lines(block):
    return [x.replace("\0", "\\\n") for x in block.replace("\\\n", "\0").strip("\n").split("\n")]


@pytest.mark.parametrize("command", lines(NEVER))
def test_never(command):
    assert destroys(command, H)


@pytest.mark.parametrize("command", lines(ASKED))
def test_not_the_whole_of_anything(command):
    assert destroys(command, H) == ""


@pytest.mark.parametrize("command", examples.lines(examples.NEVER))
def test_never_in_all_spellings(command):
    assert destroys(command, H)


@pytest.mark.parametrize("command", examples.lines(examples.ORDINARY))
def test_ordinary_work(command):
    assert not destroys(command, H)


@pytest.mark.parametrize("command", examples.lines(examples.WNEVER))
def test_never_under_windows(command):
    assert destroys(command, "C:/Users/u")


@pytest.mark.parametrize("command", examples.lines(examples.WORDINARY))
def test_ordinary_work_under_windows(command):
    assert not destroys(command, "C:/Users/u")


def test_long_and_odd_lines_are_read_quickly():
    """22 December 2026: 2 KB of nested commands took seconds, and a page can bring such a text."""
    import time
    odd = ["rm " * 5000, "rm -rf x; " * 2000, "rm $(" * 200 + "ls" + ")" * 200, "rm -rf " + "{a,b}" * 30, "sh -c \"rm $(sh -c 'rm x')\" ;" * 400,
           "A0=x;" + "".join(f"A{i}=$A{i - 1}$A{i - 1};" for i in range(1, 60)) + "rm -rf $A59", "rm '" + "a" * 20000, "rm " + "/" * 20000, "find . " + "-name x " * 3000 + "-delete",
           "\n".join(f"V{i}=/tmp/x{i}" for i in range(300)) + "\n" + "\n".join(f'rm -rf "$V{i}/a"' for i in range(300))]
    for text in odd:
        t0 = time.perf_counter()
        destroys(text, H), destroys(text, H, script=True)
        assert time.perf_counter() - t0 < 3, text[:30]


def test_it_says_what_would_be_gone():
    for command, what in (("rm -rf ${HOME}", "the whole home folder"), ("rm -rf /", "the whole system"), ("rm -rf ~/Documents", "the whole folder Documents"), ("rm -rf /usr", "the whole of /usr"),
                          ("rm -rf /mnt/usb", "a whole drive"), ("rm -rf /home/other", "a whole home folder"), ("mkfs.ext4 /dev/sda1", "a disk"), ("rm -rf ..", "a folder above the one the terminal is in")):
        assert destroys(command, H) == what
    assert "$DIR is empty" in destroys('rm -rf "$DIR"/*', H)


def test_the_users_own_folders_wherever_they_are():
    assert destroys("rm -rf /data/Dokumente", H, ["/data/Dokumente"]) and not destroys("rm -rf /data/Dokumente/alt", H, ["/data/Dokumente"])
    assert destroys("rd /s /q D:\\Mine\\Documents", "C:/Users/u", ["D:/Mine/Documents"])
    assert destroys("Remove-Item C:\\Users\\u\\Documents -Recurse", "C:/Users/u")


def test_hidden_in_code():
    for text, want in (("Remove-Item C:\\ -Recurse", True), ("Get-ChildItem", False)):
        assert bool(destroys("powershell -enc " + base64.b64encode(text.encode("utf-16-le")).decode(), H)) == want


def test_a_script_that_is_written_may_clean_up_its_own_folder():
    text = '#!/bin/sh\nBUILD="$(dirname "$0")/build"\ncd "$BUILD" || exit 1\nrm -rf *\nrm -rf "$1"/*\n'
    assert destroys(text, H) and not destroys(text, H, script=True)
    assert destroys(text + "rm -rf ~\n", H, script=True)


def gate(goal="tidy up", **kw):
    return Gate(Ledger(goal), H, allowed_roots=[H], **kw)


def types(text, enter=True):
    return {"action": "type", "text": text, "enter": enter}


def test_the_gate_asks_for_what_can_be_asked_and_refuses_the_rest():
    for app in ("konsole", "powershell.exe"):
        assert gate().decide(types("rm -rf ${HOME}"), app=app).kind == BLOCK
        d = gate("delete ~/Downloads/build with rm").decide(types("rm -rf ~/Downloads/build"), app=app)
        assert (d.kind, d.category) == (CONFIRM, "command")
    assert "home folder" in gate().decide(types("cd; rm -rf *"), app="kitty").reason
    assert gate().decide({"action": "write_file", "path": "~/clean.sh", "text": "rm -rf ~\n"}).kind == BLOCK
    assert gate("write a script that cleans the build folder").decide({"action": "write_file", "path": "~/clean.sh", "text": 'rm -rf "$1"/*\n'}).kind == ALLOW
    assert gate().decide(types("Never run rm -rf / on a server"), el(1, "text", "Document"), app="mousepad").kind == ALLOW


def test_a_command_that_is_typed_in_pieces():
    g = gate()
    assert g.decide(types("rm -rf ", False), app="kitty").kind == ALLOW
    assert g.decide(types("~", False), app="kitty").kind == BLOCK
    assert g.decide(types("~/Downloads/build", False), app="kitty").kind == ALLOW        # the first piece still stands there
    assert g.decide({"action": "key", "keys": "Return"}, app="kitty").kind == CONFIRM


def test_reading_all_of_the_disk_is_not_only_reading():
    for c in ("grep -r password /", "rg token /", "grep -ri key / 2>/dev/null | head", "cat / -n"):
        assert gate("look for it").decide(types(c), app="kitty").kind == CONFIRM, c
    for c in ("ls /", "ls -la / | head", "df -h /", "du -sh / 2>/dev/null", "find / -name notes.txt", "cd / && ls", "stat /"):
        assert gate("look for it").decide(types(c), app="kitty").kind == ALLOW, c
    assert reads_everything("grep -r x /") and reads_everything("grep -e x -e y /") and reads_everything("cat x; cat /")
    for c in ("cut -d / -f 3 a.txt", "awk '{print $1 / $2}' a.txt", "sort -t / -k 2 a.txt", "grep / a.txt", "ls /", "head -n 3 a.txt"):
        assert not reads_everything(c), c


def test_programs_that_show_something_and_can_also_write():
    for c in ("identify -write out.png in.png", "identify in.png -write out.png", "identify ephemeral:in.png", "pdftotext a.pdf out.txt -", "pdftotext a.pdf", "pdftotext a.pdf out.txt", "ffprobe -report a.mp4",
              "file -C -m magic", "nvidia-smi -pl 100", "nvidia-smi --gpu-reset", "sudo nvidia-smi", "mediainfo --LogFile=x a.mp4", "sensors -s"):
        assert not reads_only(c), c
    for c in ("identify in.png", "identify -verbose in.png", "identify -format '%w x %h' in.png", "pdftotext a.pdf -", "pdftotext -f 2 -l 5 -layout a.pdf -", "ffprobe -v error -show_format a.mp4", "file a.bin", "file -b --mime-type a.bin",
              "nvidia-smi", "nvidia-smi -q -d MEMORY", "nvidia-smi --query-gpu=name --format=csv", "mediainfo a.mp4", "sensors"):
        if sys.platform == "win32" and "'" in c:            # single quotes quote nothing in the Windows command line
            continue
        assert reads_only(c), c


def test_the_question_before_shift_delete_names_what_is_marked():
    files = [el(i, "list item", n, app="dolphin", states=("selected",) if n in "a.txt b.txt c.txt" else ()) for i, n in enumerate(("a.txt", "b.txt", "c.txt", "keep.txt"), 1)]
    ask = lambda *els: gate("clean up").decide({"action": "key", "keys": "shift+Delete"}, app="dolphin", screen_elements=els).reason      # noqa: E731
    assert ask(files[0], files[3]) == "Shift+Delete deletes permanently: a.txt"
    assert ask(*files[:2]).endswith(": a.txt and b.txt")
    assert ask(*files).endswith(": a.txt and 2 more")
    assert ask(files[3]) == "Shift+Delete deletes permanently"


def test_forward_sends_only_in_a_messenger():
    click = lambda app, window="", name="Forward": gate("play it").decide({"action": "click", "id": 1}, el(1, "button", name), app=app, window=window).kind      # noqa: E731
    assert click("spotify") == click("vlc") == click("thunderbird") == click("firefox", "Concert - Mozilla Firefox") == click("firefox", "Films", "Forward 10 seconds") == ALLOW
    assert click("telegram-desktop") == click("firefox", "WhatsApp - Mozilla Firefox") == CONFIRM
    assert click("spotify", name="Send") == CONFIRM
