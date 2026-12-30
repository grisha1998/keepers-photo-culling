#!/bin/bash
# Tries updates on a Mac: an update in which everything is different, the window too. Used by .github/workflows/mac.yml, after build.sh made out/Keepers.dmg, Keepers was put in Applications,
# and it was opened and set up once with KEEPERS_HOME="$HOME/Keepers trial". It ends with an error when anything was not as it has to be.
app=/Applications/Keepers.app; home="$HOME/Keepers trial"; shelf="$PWD/trial/update"; t="$PWD/installer/trial"; mine=$(tr -d '\r\n' < installer/version.txt); failed=0
mkdir -p "$shelf" /tmp/kept "$HOME/tools"; cp -R $app/Contents/Resources/python "$HOME/tools/"; py="$HOME/tools/python/bin/python3 -B -X utf8"

must() { local what=$1; shift; if "$@"; then echo "   yes: $what"; else echo "   NO: $what"; failed=1; tail -n 40 "$home/app.log" | cut -c1-300; ls "$home/updates"; ps -axo command= | grep "[K]eepers" | cut -c1-200; fi; }
soon() { for i in $(seq 90); do "$@" && return 0; sleep 1; done; return 1; }
is() { local s; s=$(curl -s http://127.0.0.1:8377/api/ping | tr -d ' '); [[ $s == *"\"build\":\"$1\""* && $s != *'"setup":true'* ]]; }
app_is() { [ "$(defaults read $app/Contents/Info CFBundleShortVersionString 2> /dev/null)" = "$1" ]; }
window_in() { ps -axo comm= | grep "MacOS/Keepers$" | grep -qF "$1"; }
sealed() { codesign --verify --strict $app; }
scanned() { [ "$(curl -s http://127.0.0.1:8377/api/home | grep -o '"scenes"' | wc -l)" -ge 1 ]; }
close() { pkill -x Keepers; sleep 1; curl -s -X POST -H "X-Keepers: 1" -d "{}" http://127.0.0.1:8377/api/close > /dev/null; sleep 4; }
open_() { echo "== $1"; open --env KEEPERS_HOME="$home" --env KEEPERS_UPDATES=http://127.0.0.1:9100 --env KEEPERS_PICTURE="$PWD/trial/$1.png" $app; }
fresh() { close; chflags nouchg $app; rm -rf $app "$home"; cp -cR "$HOME/home kept" "$home"; hdiutil attach -nobrowse -quiet -mountpoint /tmp/kept "$1"; ditto /tmp/kept/Keepers.app $app; hdiutil detach -quiet /tmp/kept; }

close; rm -rf "$home/updates"; cp -cR "$home" "$HOME/home kept"
echo "---------- the update, and the disk image of the same version"
$py "$t/newer.py" make "$shelf" 9.9.9 python exiftool library model design || exit 1
nohup $py "$t/newer.py" serve "$shelf" > trial/shelf.log 2>&1 &
sleep 2; cp -R . ../newer
(cd ../newer && rm -rf out trial && $py "$t/newer.py" tree . "$shelf" && echo 9.9.9 > installer/version.txt && bash installer/mac/build.sh out) || exit 1
cp ../newer/out/Keepers.dmg "$shelf/" && $py "$t/newer.py" make "$shelf" 9.9.9 python exiftool library model design window || exit 1
ls -la "$shelf"

echo "---------- from the version that people have"
gh release download -R grisha1998/keepers-photo-culling "${1:-v1.2.0}" -p Keepers.dmg -O /tmp/published.dmg || exit 1
fresh /tmp/published.dmg; open_ from-published; old=$(defaults read $app/Contents/Info CFBundleShortVersionString); must "$old is open" soon is "$old"
must "it updates itself" $py "$t/trial.py" update 8377
sleep 8; must "9.9.9 is open" is 9.9.9; must "in the app of $old" app_is "$old"; must "the scans are there" scanned; screencapture -x trial/screen-from-published.png
close; open_ from-published-again; must "the second time, the new app is in Applications" soon app_is 9.9.9
sleep 8; must "9.9.9 is open" soon is 9.9.9; must "its window is the one in Applications" soon window_in $app; must "the app is sealed" sealed; must "the scans are there" scanned; screencapture -x trial/screen-from-published-again.png
cat "$home/updates/state.json"; echo; ls "$home" "$home/updates" "$home/models"
must "the model that is not needed any more is gone" [ ! -e "$home/models/geocalib" ]; must "the new model is there" [ -s "$home/models/trial/new.bin" ]
close; open_ from-published-third; must "the third time, 9.9.9 is open" soon is 9.9.9

echo "---------- from this version"
fresh out/Keepers.dmg; open_ from-this; must "$mine is open" soon is "$mine"
must "it updates itself" $py "$t/trial.py" update 8377
sleep 8; must "9.9.9 is open" is 9.9.9; must "in the app of $mine" app_is "$mine"; screencapture -x trial/screen-from-this.png
must "it goes back" $py "$t/trial.py" back 8377
sleep 5; must "$mine is open" is "$mine"; close; open_ back; must "$mine is open the next time too" soon is "$mine"
must "whoever asks gets the same update again" $py "$t/trial.py" update 8377

echo "---------- macOS does not let the app be replaced"
sleep 5; close; chflags uchg $app
open_ refused; must "9.9.9 is open" soon is 9.9.9; must "its window is the new one, from the folder of Keepers" soon window_in "$home/updates/window-"; must "the old app was left alone" app_is "$mine"; screencapture -x trial/screen-refused.png
sleep 5; close; open_ refused-again; must "9.9.9 is open the next time too" soon is 9.9.9; must "the app is sealed" sealed

echo "---------- a version that does not work"
fresh out/Keepers.dmg; $py "$t/newer.py" make "$shelf" 9.9.8 python broken; open_ broken; must "$mine is open" soon is "$mine"
echo "it has to say that nothing was changed:"; must "it is not taken" bash -c "! $py '$t/trial.py' update 8377"
must "$mine is still open" is "$mine"; must "the app is $mine" app_is "$mine"; must "the app is sealed" sealed
rm -rf "$shelf"
[ $failed = 0 ] && echo "everything was as it has to be" || echo "SOMETHING WAS NOT AS IT HAS TO BE"
exit $failed
