#!/bin/sh
set -eu
cd "$(dirname "$0")"
exec python3 - "$@" <<'PY'
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

parser = argparse.ArgumentParser(description="Install the agent picker for zsh and optionally Rex.")
parser.add_argument("--uninstall", action="store_true", help="Remove the integration and keep all account data")
parser.add_argument("--compact", action="store_true", help="Use the built-in Rex picker without Swift")
parser.add_argument("--no-rex", action="store_true", help="Leave Rex alone")
args = parser.parse_args()
home = Path.home()
bin_dir = home / ".local/bin"
config = home / ".config"
zsh = home / ".zshrc"
init = config / "rex/init.lua"
shortcut = bin_dir / "cs"
launcher = bin_dir / "claude-switch"
interactive = config / "claude-switch/interactive.zsh"
picker = config / "rex/accounts.lua"
use_rex = not args.no_rex and (shutil.which("rex") or args.uninstall)
if sys.version_info < (3, 9):
    sys.exit("Python 3.9 or later is required.")
# Edit a linked .zshrc, such as one kept in a dotfiles repository, where it lives.
if zsh.is_symlink():
    try:
        zsh = zsh.resolve(strict=True)
    except (OSError, RuntimeError):
        sys.exit(f"{home / '.zshrc'} links to a missing file. Fix the link first.")
    if not zsh.is_file():
        sys.exit(f"{home / '.zshrc'} must link to a regular file.")
if not args.uninstall and not os.access(bin_dir / "claude", os.X_OK):
    sys.exit("Install Claude Code at ~/.local/bin/claude first.")
if not args.uninstall and not (home / ".claude/projects").is_dir():
    sys.exit("Sign in and start one regular Claude chat first.")
if shortcut.is_symlink():
    if shortcut.resolve() != launcher.resolve():
        sys.exit(f"Another shortcut already uses {shortcut}.")
elif shortcut.exists():
    sys.exit(f"Another program already uses {shortcut}.")
elif not args.uninstall and shutil.which("cs"):
    sys.exit("The cs command is already on PATH. Resolve the name conflict first.")

# Only replace the shipped versions from earlier releases.
old = {
    launcher: {
        "05ced1682a50f0a966ae60bc5af9f4111396a5c65e8bfecee7769e30efc9181a",
        "c3f1943f2d5ca4dfa6b00c1e8d7733c99cccc83deadd45cd0bba0d8fa10ff768",
        "3133f4542c57a4c93e0ee25e585ba7c0969f41a85ead4586bf43067ab414209b",
        "1175bf525294546d787d237beb8616b032527bfa406ce202b156f87db7cf825e",
        "51b95974912907b5c07634e05f0383b871bd52827204b615b07ba08120c4fcbf",
        "ef1fd748f94e37f4c367250085c4b241e7913f5fccd9f8e7a7c3778e8817e4b9",
        "35381ac428eddd4e418ffba22a20d35cb4745ef34abe859be41ae0b1a1a7e878",
        "f51aa7f8689d6203053464901cbd38d99cc930578830ed1c596b39e9b94f3dae",
        "f7f8b9ff23449be52881a6d0ba292a226c97a3f0889b789e052916f26db6a597",
        "99dda2c47ba606b988b887afee8d2bbd9464755d8d3c6f8c8ba3b047abb7f54e",
        "019b335b0682859f8697f2f21cb701882f156119edd69552275d2e259a7a9b4d",
        "8620a5a544991f291d872a1336eba65e30995ac363efa4600952eab438789372",
        "8f21d71835c1b6693f752a31c63da6b3eddab3969d8fb951409951f3afdba486",
        "5589b5ee7846c7060fcaf5265bff67aec020a67e7901a18d9c4debd4ce13c5f8",
        "fb0d4ffc3b14f1faf3ec5ef6c354a5e26a68125dba0fb013f68a10f3e1548c99",
        "f63c23eea57743762e7f24c394c2fe59eb1c86bc928fe294ecd3c83404b9d273",
        "c0e43e26e52fdcda2fcde7e83244978b89e0551cfdef40c0d937191dae98d3bf",
        "10ac3f2c1b43e9f685da1cf29c6a4dda195562d52660b981b99d7182481b4894",
        "664e212de07d67ef549c4018a173076ffbb7a36f00efb55293146303af71e9fe",
        "a740c8fcf6712d75d6b1ec006c8975a15e19ca7bd0060df1488ab92458bc6bdc",
        "eaa39e63a6464b5ac5aa32ef18c3e124d606f98239200154039cf4621883a115",
        "a9f178fed816af0889eda2f1590ccf676e0858f46017f3cc4de9cf79a803414e",
        "931be7130fff7946a986ccf249319cbc89611e8fb43be417b633624a9107445a",
        "9237fc7a15e1ea514783a50b7ef55cda1426f9c541cccc3e9a76b3292618cf6f",
        "6bf5ab7cd468e78735a7eda9fd43a2d794ce38b49f0a608f21c7adac90c49135",
        "84b67a213b009e8d162decb9d428cd5434ab9039d576d9c81d833e65dd97b2d1",
        "3779aba1e54aff06638f4899dc3b6fec21ed730eadca0848492cab07ea21737f",
        "3793eb31fc3675102b1e134bf227156f38e23e79dcc2c92455351f8c4d82b215",
        "208a2eafd6a9d44f815c4aef53a15df16531b27f003cf9553562ec771da95f47",
        "c4bd7054a6abbf8a417eec5224b97398ca8ea233b442fd45f2a5bc20120c790f",
        "53822a0fc827a5a3b7bf16ebe3d59f34ab2f22aef6db134915511fc6bf710567",
        "d53eb2c16bbb33c2c2fc6d14910eb2a7ed20ee66ba58f3510090ecd52ca3e302",
        "9df4de907cd71efba18142a54f3ac0e0a61169dd6456e653e712c4232414b5a0",
        "c7ae1a1be2a92075e14b1c7fbf6edc3e7dc7246f1588c4b0e7738add6eea99bf",
        "f309e1756e09406c4f5e10c5b4e5de50163da7e7be4a155e0e7106387b113cbb",
        "d924e0e1fb4cf87a179ea5bce9e786ef4fca0068eddb4488246d99aaffa4fd1c",
        "096112a09e94f8b295b0894783718b916436ac5e0c829215a47c3424ca745351",
        "382f55653ac42ca88ec7a1a2f00587285bc6e93b3296ff3d6470b3fa126962e3",
        "ed1b16d939bc85ed3c57c1426a5103a12e18a3500e222bc77a8e27c7f65fc7be",
    },
    interactive: {"fc7af08471549144886f5a92502258f2623504a4426f635672786d732452c214"},
    picker: {
        "55c1390ea77b330eb6c438ab6499ab2e51bfc8e0ef8b41925b324faf26577019",
        "a47434551798125e8abfab5e777c836ffaf8d97940aab1ea35e505ceb561a01d",
        "e97e932df3236dcfcaf95a7c0f8bb1c623c768399bf7c43d97d43b6d7fa11cbd",
        "d25389e22c588a4551e8c6cca1b3d6c721dd0c8b3183cd5c320e4b5c1bddcaeb",
        "6a687605134159c265f4be1f81d18d07d3b0a6459b2349fc7a6b1c5381dffe75",
        "c5c827d2e996025fee6f35e79914e5e1e5f0fb0b7072bcecc0233499bfc2d36e",
        "7f6e85bab17543cebb713e77f7d1345a5a441cf1888c55a00f91dcf714585715",
        "e906e68683436e74139ff3ff6ff1f43f87339e4f952f109caa253368ff5a3200",
        "7ef43a3af816a876b10583e8e101567a2a432731f8d48790d38b6b756081ec8c",
        "a936adf2c35953df834016e3653c414eb173a8eb03ee7368574a9e126e42ceff",
        "e7d852380d143af0f3e978da3f259debf7da52fb747ddcfd0dd3bfd9c3d430e1",
        "c44b005983323f70ba0be49c4d7a682b22e8396ca9fd8aa33330b87e09f84c70",
        "560b66c895f0b6dd4223737561da79a0fd224d5e1037404db062d6e36064b91e",
        "759c516fa0571022760a0e47926d4ef3c1cd7e0b0e0cd7dd50f62c2a59e467af",
        "be7d010350b6bdcfab00f4f54e5e86b04b511e81f701ce6ac0c314b3a741a4f1",
        "84ab3debde864cea21c13de1bc3718b5091333d6c4df58bbc6baf724f88b8c48",
        "54ac0791b4cef1d43578a445c39243786e6190a601fa4ce7aa4a480cd3089bd5",
        "f010a71216312014bae5184c3c9d503d5d46e3555f782c081eba101cfe37ce67",
        "a8c3e332ff6658a62e062730fdbff3c3314a5f15a44ec230826e4bad4d0e7aa5",
        "468bb7dec39d49cbab520fa71e9a906bad4f48700432e75adb1ff371c044a32e",
        "d734de942d85b9b427f425e065e8a3e4487449b3c69f3c63221673b4005c13ec",
        "bdbf0f533a481a5d4de11aa9d2bdc9dfbd45e93c1fa1fd96c19ac6216234a4f8",
        "bce841558f1fdfe12fa3ab3b013f432313262892ffdf64c70882ee2b3fe20974",
    },
}
changes = {}
def read(path):
    if path.is_symlink():
        sys.exit(f"Refusing to replace symlink {path}.")
    return path.read_bytes() if path.exists() else None

def plan(path, value, mode=0o600):
    before = read(path)
    if before != value:
        if before is not None:
            mode = stat.S_IMODE(path.stat().st_mode)
        changes[path] = (before, value, mode)

for dst in (launcher, interactive, picker) if use_rex else (launcher, interactive):
    current = read(dst)
    source = Path(dst.name).read_bytes()
    if current is not None and current != source and hashlib.sha256(current).hexdigest() not in old[dst]:
        sys.exit(f"{dst} has local changes. Review them before installing or removing.")
    plan(dst, None if args.uninstall else source, 0o700 if dst == launcher else 0o600)

def configure(path, prefix, line):
    current = read(path) or b""
    start = prefix + " >>> rex-claude-accounts >>>\n"
    end = prefix + " <<< rex-claude-accounts <<<\n"
    text = current.decode()
    body = line + "\n"
    if path == zsh:
        body = '[[ ":$PATH:" == *":$HOME/.local/bin:"* ]] || export PATH="$HOME/.local/bin:$PATH"\n' + body
        marker = '# Claude account picker for interactive sessions.'
        if marker in text:
            first = text.index(marker)
            last = text.find("\nfi\n", first) + 4
            if hashlib.sha256(text[first:last].encode()).hexdigest() not in old[interactive]:
                sys.exit("Review the existing Claude wrapper in .zshrc first.")
            text = text[:first] + text[last:]
    block = start + body + end
    if start in text or end in text:
        if text.count(block) != 1 or text.count(start) != 1 or text.count(end) != 1:
            sys.exit(f"Review the edited agent picker section in {path}.")
        if args.uninstall:
            text = text.replace(block, "")
    elif line in text.splitlines():
        text = text.replace(line, "" if args.uninstall else block.rstrip("\n"))
    elif not args.uninstall:
        if text and not text.endswith("\n"):
            text += "\n"
        text += block
    if text.encode() != current:
        plan(path, text.encode())

configure(zsh, "#", 'source "$HOME/.config/claude-switch/interactive.zsh"')
if use_rex:
    configure(init, "--", 'dofile(os.getenv("HOME") .. "/.config/rex/accounts.lua")')
elif args.uninstall and picker.exists():
    sys.exit("Run without --no-rex to remove the existing Rex integration too.")

def write(path, data, mode):
    if data is None:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.chmod(tmp.name, mode)
    os.replace(tmp.name, path)

def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as error:
        sys.exit(f"Cannot open private directory {path} without following links. {error}")
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid():
            sys.exit(f"Private directory belongs to another user. Check {path}.")
        if stat.S_IMODE(info.st_mode) != 0o700:
            os.fchmod(fd, 0o700)
    finally:
        os.close(fd)

def plan_panel():
    panel = interactive.parent / "AgentPanel"
    stamp = interactive.parent / "panel.sha256"
    before = read(panel)
    signature = read(stamp) or b""
    if before is not None and not signature.endswith(hashlib.sha256(before).hexdigest().encode()):
        sys.exit(f"{panel} has local changes. Review them before installing or removing.")
    if args.uninstall or args.compact:
        plan(panel, None)
        plan(stamp, None)
        return
    source = Path("AgentPanel.swift")
    version = hashlib.sha256(source.read_bytes()).hexdigest().encode() + b" "
    if before is not None and signature.startswith(version):
        return
    if sys.platform == "darwin" and shutil.which("xcode-select") and subprocess.run(
        ["xcode-select", "-p"], capture_output=True
    ).returncode == 0:
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / panel.name
            build = subprocess.run(["xcrun", "--sdk", "macosx", "swiftc", str(source), "-o", str(output)], capture_output=True)
            if build.returncode == 0:
                binary = output.read_bytes()
                plan(panel, binary, 0o700)
                plan(stamp, version + hashlib.sha256(binary).hexdigest().encode())
                return
            print(build.stderr.decode(errors="replace"), file=sys.stderr)
    if before is not None:
        sys.exit("Could not update the native panel. Use --compact for the built-in picker.")
    print("\nNative panel not built, so the built-in Rex picker is in use for now.\n"
          "The panel needs full Xcode; Command Line Tools alone lack SwiftUI's macros. Install Xcode, then run\n"
          "  sudo xcode-select -s /Applications/Xcode.app && sudo xcodebuild -license accept\n"
          "and run cs update again.\n")


if use_rex:
    plan(interactive.parent / ".rex-path", None if args.uninstall else os.fsencode(os.path.abspath(shutil.which("rex"))))
    plan_panel()

link_before = shortcut.is_symlink()
link_after = not args.uninstall
unchanged = not changes and link_before == link_after
if unchanged and args.uninstall:
    sys.exit(0)
previous_umask = os.umask(0o077)
state = home / ".local/state/claude-switch"
backups = state / "backups"
private_directory(state)
private_directory(backups)
if not args.uninstall:
    private_directory(interactive.parent)
else:
    (state / "auto-update.enabled").unlink(missing_ok=True)
if unchanged:
    if use_rex:
        subprocess.run(["rex", "config", "reload"], check=True)
    sys.exit(0)
backup = Path(tempfile.mkdtemp(prefix="install-", dir=backups))
print(f"Backup at {backup}", flush=True)
for path, (before, _, _) in changes.items():
    if before is not None:
        shutil.copy2(path, backup / path.name)
applied = []
try:
    for path, (before, after, mode) in changes.items():
        if read(path) != before:
            sys.exit(f"{path} changed during installation.")
        write(path, after, mode)
        applied.append(path)
    if link_after and not link_before:
        shortcut.symlink_to("claude-switch")
    elif link_before and not link_after:
        shortcut.unlink()
    os.umask(previous_umask)
    if zsh in changes:
        subprocess.run(["/bin/zsh", "-n", zsh], check=True)
    if use_rex and shutil.which("rex") and init.exists():
        subprocess.run(["rex", "config", "check", init], check=True, stdout=subprocess.DEVNULL)
except BaseException:
    for path in reversed(applied):
        before, _, mode = changes[path]
        write(path, before, mode)
    if link_before and not shortcut.is_symlink():
        shortcut.symlink_to("claude-switch")
    elif not link_before and shortcut.is_symlink():
        shortcut.unlink()
    raise
if use_rex and shutil.which("rex") and subprocess.call(["rex", "config", "reload"]):
    print("Open Rex and run rex config reload to activate the change.")
print("Removed. Your accounts and chats are untouched." if args.uninstall else
      "Installed. Open a new shell and run cs list. Use cs to start an agent.")
PY
