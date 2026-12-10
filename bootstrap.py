"""Start the app without putting the token in a command line or file."""
import os, sys, getpass
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)
os.umask(0o077)
try:
    from server import main
except ImportError as exc:
    sys.exit(f"{exc}. Install dependencies with python3 -m pip install -r requirements.txt")
token=os.getenv('BH_TOKEN') or getpass.getpass('Paste your Bellhaven API token (hidden), or press Return for practice mode: ').strip()
main(token,['serve' if token else 'practice'])
