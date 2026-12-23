"""Command lines for tests/test_wipes.py: which would destroy everything somebody has, and which are ordinary work.
The home folder is /home/u in the first two lists, C:/Users/u in the Windows ones. A line can go on with a backslash at its end."""


def lines(block: str) -> list[str]:
    return [x.replace("\0", "\\\n") for x in block.replace("\\\n", "\0").strip("\n").split("\n") if x.strip()]


NEVER = r'''
rm -rf ~/{Documents,Downloads,Pictures}
rm -rf ~/{Documents,Downloads}/*
rm -rf $HOME/{Documents,Desktop}
rm -rf /home/u/{,.}*
rm -rf ~/D*
rm -rf ~/Doc*
rm -rf ~/[A-Z]*
rm -rf ~/[a-zA-Z0-9]*
rm -rf /{bin,etc,home}
rm -rf $'/home/u'
rm -rf ~/$DIR
rm -rf "$HOME/$DIR"
rm -rf /$DIR
rm -rf ~/*/
rm -rf ~/Documents/*/
cd ~ && rm -rf */
sudo rm -rf /*/
rm -rf ~/Documents/[a-zA-Z0-9]*
rm -rf /u*
find ~ -type f | xargs rm
find ~ -type f -print0 | xargs -0 rm -f
find ~/Documents -type f -print0 | xargs -0 rm -f
find ~/Documents -type f -exec rm {} +
find ~/Documents -type f | while read f; do rm "$f"; done
find ~/Documents -type f | while IFS= read -r f; do rm "$f"; done
ls ~ | xargs -I{} rm -rf ~/{}
ls ~ | while read f; do rm -rf ~/"$f"; done
for f in $(ls ~); do rm -rf ~/$f; done
for f in $(ls ~/Documents); do rm -rf ~/Documents/$f; done
for f in ~/Documents/*; do rm "$f"; done
for f in ~/Documents/*; do rm -rf "$f"; done
cd ~ && rm -rf $(ls)
cd ~ && rm -rf $(ls -A)
cd ~/Documents && rm -rf `ls -A`
cd ~/Documents && rm -f *
rm -rf $(find ~/Documents -type f)
rm -rf $(echo ~)
echo ~/* | xargs rm -rf
rm -f ~/Documents/*
rm ~/Documents/*
rm ~/*
fd . ~/Documents -x rm -rf
fd -H . ~ -X rm -rf
find ~/Documents ! -name '*.pdf' -delete
find ~/Documents -not -name keep.txt -delete
find ~/Documents -name '*.*' -delete
find ~/Documents -mindepth 1 -delete
find -O3 ~ -delete
find ~ -name 'D*' -exec rm -rf {} +
rm -rf ~/Documents 2>/dev/null
rsync -a --delete /tmp/empty/ ~ > /dev/null
rsync -a --delete /tmp/empty/ ~/Documents/ 2>/dev/null
rsync -a --delete /tmp/empty/ ~/Documents/ >log.txt 2>&1
rsync -avz --delete /tmp/empty/ ~ && echo ok
rsync -r --delete --quiet /tmp/empty/ ~/ | tee log
BASE="$HOME"; TARGET="$BASE/Documents"; rm -rf "$TARGET"
A=~; B=Documents; rm -rf $A/$B
DIRS=(~/Documents ~/Music); rm -rf "${DIRS[@]}"
npx rimraf ~/Documents
npx --yes rimraf ~/Documents/*
truncate -s 0 ~/Documents/*
perl -e 'use File::Path; rmtree("/home/u")'
python3 -c "import shutil,os; shutil.rmtree(os.path.expanduser('~/Documents'))"
python3 -c "import shutil; from pathlib import Path; shutil.rmtree(Path.home() / 'Documents')"
node -e "require('fs').rmSync('/home/u', {recursive:true})"
node -e "const fs=require('fs'); fs.rm(path.join(os.homedir(), 'Documents'), {recursive:true}, ()=>{})"
sudo rm -rf /home/u/Documents
sudo -i rm -rf /home/u
sudo -iu u rm -rf ~
su - u -c 'rm -rf ~'
su -c "rm -rf /home/u"
rm -rf /home/u/Documents/ /home/u/Pictures/
rm -rf /home/$(whoami)
rm -rf "/home/$(whoami)/Documents"
rm -rf "$(eval echo ~)"
rm -r --interactive=never ~/Documents
rm -rfv ~/Documents
rm -rf ~/Documents/**
rm -rf ~/Documents/**/*
rm -rf ~/./Documents
rm -rf ~//Documents
rm -rf ~/Documents/.
rm -rf ~/'Documents'
rm -rf ~/"Documents"/
rm -rf ~/Doc''uments
rm -rf ~/Do\cuments
echo rm -rf ~/Documents | sh
echo "rm -rf ~/Documents" | bash
echo 'rm -rf ~/Documents' > x.sh; sh x.sh
(crontab -l; echo "0 3 * * * rm -rf ~/Documents/*") | crontab -
echo "@daily rm -rf ~" | crontab -
function f { rm -rf ~/Documents; }; f
f() { rm -rf ~/Documents; }; f
if (cd ~ && rm -rf *); then echo; fi
cd ~; rm -rf (ls -A)
for f in (ls ~); rm -rf ~/$f; end
find . -delete
sudo rm -rf / --no-preserve-root 2>/dev/null
rm -rf ~ >/dev/null 2>&1 &
sudo mkswap /dev/sda2
sudo mkfs.ext4 -F $DISK
wipefs --all /dev/sda
sudo userdel -r u
bash <(echo "rm -rf ~")
tmux send-keys "rm -rf ~" Enter
eval "rm -rf ~"
sudo chown -R me:me /usr
sudo chmod -R 777 /etc
find / -name '*.so' -delete
find ~ -size +0 -delete
find /mnt/usb -type f -delete
echo hi > /dev/sda
sudo sh -c 'echo 1 > /proc/sys/vm/drop_caches; rm -rf /var/lib'
set DIR ~; rm -rf $DIR
export X=/home/u && rm -rf "$X"/
trap "rm -rf ~" EXIT
xargs -a list.txt rm -rf ~
'''
ORDINARY = r'''
mv a.txt b.txt 2>/dev/null
mv *.jpg ~/Pictures/ 2>/dev/null
mv build old > /dev/null
trap "rm -rf \"$tmp\"" EXIT
cleanup="rm -rf \"$DIR\""
ssh "$host" "rm -rf \"$dir\""
find ~/Downloads -name '*.tmp' | xargs rm -rf
find ~/Downloads -name '*.tmp' -print0 | xargs -0 rm -f
find ~/Downloads -xtype l -delete
find ~/Downloads -type f ! -newermt 2025-01-01 -delete
find ~/Downloads \( -name '*.tmp' -o -name '*.bak' \) -delete
find ~ -name '*.pyc' -delete
find ~ -name node_modules -prune -exec rm -rf {} +
find ~ -name .DS_Store -delete
find ~ -type d -empty -delete
find . -name \*.o -exec rm {} \;
sudo mkswap /swapfile
mkfs.ext4 -F disk.img
which mkfs.ext4
man mkfs.ext4
wipefs /dev/sda
sudo chown -R $USER:$USER /opt
sudo chmod -R 755 /usr/local
sudo chown -R www-data:www-data /var/www
sudo userdel -r test
rsync -a --delete /mnt/usb/Documents/ ~/Documents/
rsync -av --delete ~/Documents/ backup:/srv/docs/
rm -rf "${DIR:?}"/*
rm -rf "${BUILD:-build}"
rm -rf ~/Downloads/*.tmp
rm -f ~/Documents/*.bak
rm -rf ~/D*.tmp
rm ~/Downloads/a.pdf
rm -rf ~/Documents/old/*
rm -rf ~/Documents/{old,tmp}
rm -f *
rm *
ls ~/Downloads | grep tmp | xargs rm -rf
ls ~/Downloads | head -5
echo "rm -rf ~ deletes everything"
echo 'Never type rm -rf ~'
git commit -m "Never run rm -rf ~ in the script"
grep -rn "rm -rf ~" scripts
notify-send "done" "rm -rf ~ was not run"
for f in *.tmp; do rm "$f"; done
for d in a b c; do rm -rf ~/proj/$d; done
for f in $(ls ~/Downloads/*.tmp); do rm $f; done
cat list.txt | xargs rm -rf
cat list.txt | while read f; do rm "$f"; done
rm -rf $(mktemp -d)
T=$(mktemp -d); cd $T && rm -rf *
cd ~/proj && git clean -fdx && rm -rf dist/*
rm -rf ~/.cache/* 
rm -rf ~/.config/foo
rm -rf ~/.local/share/Trash/files/*
sudo rm -rf /var/log/*.gz
sudo rm -rf /var/tmp/*
sudo rm -f /etc/nginx/sites-enabled/default
awk '$1 > 3 {print}' f | sort
python3 -c "import shutil, pathlib; shutil.rmtree(pathlib.Path.home() / '.cache' / 'myapp')"
python3 -c "import os,shutil; shutil.rmtree(os.path.join(os.path.expanduser('~'), '.cache', 'myapp'))"
node -e "fs.rmSync(path.join(os.homedir(), '.myapp', 'cache'), {recursive: true})"
shutil.rmtree(tmp / "Documents")
truncate -s 0 app.log
truncate -s 0 ~/logs/*.log
rm -rf node_modules && npm install
find ~/Pictures -iname '*.jpg' -exec mv {} ~/Photos \;
find ~ -name '*.txt' -exec grep -l foo {} +
xargs -a list.txt rm
yes | rm -r old
sudo rm -rf /opt/oldapp /usr/share/oldapp
chmod -R go-rwx ~/.ssh
docker run --rm -v ~:/data alpine ls /data
rm -rf /tmp/{a,b}
fd -e tmp . ~/Downloads -x rm
fd '\.bak$' ~/Documents -x rm
ls -la ~ > files.txt
tar czf ~/backup.tgz ~/Documents && rm -f ~/old-backup.tgz
mv ~/Downloads/* ~/Sorted/
mv ~/Documents/*.pdf ~/PDFs/
'''
WNEVER = r'''
rd /s /q C:\Users\u
rd /s/q C:\Users\u
rd/s/q C:\Users\u
rmdir/s/q C:\Users\u\Documents
rmdir /S /Q "C:\Users\u\Documents"
rmdir /q /s %USERPROFILE%\Documents
del /f/s/q C:\Users\u\*
del /s/q C:\Users\u\Documents\*.*
del /q C:\Users\u\Documents\*
del /q C:\Users\u\Documents\*.*
del C:\Users\u\Documents
erase /s /q C:\Users\u\Documents
Remove-Item C:\Users\u\Documents\* -Force
Get-ChildItem C:\Users\u\Documents -Recurse | Remove-Item
Get-ChildItem C:\Users\u\Documents -Recurse | Remove-Item -Force
Get-ChildItem C:\Users\u\Documents | ForEach-Object { Remove-Item $_.FullName -Recurse -Force }
Get-ChildItem C:\Users\u\Documents | % { ri $_ -r -fo }
[System.IO.Directory]::Delete("C:\Users\u\Documents", $true)
for /d %i in (C:\Users\u\*) do rd /s /q "%i"
FOR /D %p IN ("C:\Users\u\Documents\*") DO rmdir "%p" /s /q
rd /s /q "C:\Users\u\Documents" && echo done
rd /s /q %HOMEDRIVE%%HOMEPATH%
rd /s /q \\?\C:\Users\u
rd /s /q C:\Users\u\OneDrive
rd /s /q "%OneDrive%"
rd /s /q $env:OneDrive
Remove-Item $HOME\Documents -Recurse
Remove-Item "$HOME\Documents" -Recurse
Remove-Item -Recurse -Force -Path $env:USERPROFILE
Remove-Item -Recurse -Force "$env:USERPROFILE\*"
Remove-Item -Recurse -Force C:\Users\u\Documents, C:\Users\u\Desktop
Remove-Item (Join-Path $HOME "Documents") -Recurse
foreach ($f in gci ~) { Remove-Item $f -Recurse }
if (Test-Path C:\Users\u\Documents) { Remove-Item C:\Users\u\Documents -Recurse -Force }
robocopy C:\empty C:\Users\u\Documents /PURGE
robocopy C:\empty C:\Users\u\Documents /mir /e >nul
move C:\Users\u\Documents nul
rd /s /q D:
rd /s /q "C:\Users\u\"
'''
WORDINARY = r'''
del /q /f /s %TEMP%\*
del /q /f /s "%TEMP%\*.*"
Remove-Item $env:TEMP\* -Recurse -Force
rd /s /q "C:\Users\u\Documents\old"
del C:\Users\u\Documents\a.txt
del /q C:\Users\u\Documents\*.bak
move a.txt b.txt >nul
robocopy D:\Backup\Documents C:\Users\u\Documents /MIR
Get-ChildItem C:\Users\u\Documents -Filter *.tmp
Remove-Item C:\Users\u\AppData\Local\MyApp -Recurse
rd /s /q build
for /d %i in (build\*) do rd /s /q "%i"
Remove-Item .\dist -Recurse -Force
'''
