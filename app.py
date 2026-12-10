"""Entry point for local review, practice and read-only scheduled sync."""
import os,sys
from pathlib import Path
from server import main

if __name__=='__main__':
    os.chdir(Path(__file__).resolve().parent)
    os.umask(0o077)
    main(os.getenv('BH_TOKEN',''),sys.argv[1:])
