from pathlib import Path
import sys

grace = next(parent for parent in Path(__file__).resolve().parents if (parent / 'shared/kaggle_workflow').is_dir())
sys.path.insert(0, str(grace / 'shared/kaggle_workflow'))
from lock_thresholds import main

if __name__ == '__main__':
    main('B2-labelonly')
