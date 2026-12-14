"""Run actual notebook cells in isolated output storage for regression tests."""

from contextlib import contextmanager, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / 'SellerHub-AI-v1.1.ipynb'
CONFIG_CELLS = {1, 13, 17, 22, 27}


@contextmanager
def notebook_namespace(cells, *, overrides=None):
    """Yield executed cells; configuration overrides apply only to config cells.

    The optional fragment directory is for parallel development only. Normal
    test runs always read the delivered notebook, so copied code cannot pass
    tests while the notebook itself remains broken.
    """
    notebook = json.loads(NOTEBOOK.read_text(encoding='utf-8'))
    fragment_dir = os.environ.get('SELLERHUB_TEST_CELLS_DIR')
    with TemporaryDirectory(prefix='sellerhub-notebook-test-') as directory:
        namespace = {
            '__name__': '__notebook_test__',
            'display': lambda *args, **kwargs: None,
            'SELLERHUB_OUTPUT_DIR': directory,
        }
        with redirect_stdout(StringIO()):
            for index in cells:
                cell = notebook['cells'][index]
                if cell['cell_type'] != 'code':
                    continue
                source = ''.join(cell['source'])
                if fragment_dir:
                    source = (Path(fragment_dir) / f'cell_{index:02d}.py').read_text(encoding='utf-8')
                exec(compile(source, f'{NOTEBOOK.name}:cell-{index}', 'exec'), namespace)
                if index in CONFIG_CELLS and overrides:
                    namespace.update(overrides)
            yield namespace

