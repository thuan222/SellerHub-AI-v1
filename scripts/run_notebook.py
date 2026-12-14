"""Execute all delivered notebook cells, with optional separate Jupyter kernel."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]


def run(notebook_path, output_dir, *, timeout=180, save_executed=None, transport='tcp', engine='python'):
    try:
        import nbformat
    except ImportError as error:
        raise SystemExit('Install requirements-dev.txt before running this checker.') from error

    source = Path(notebook_path).resolve()
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    notebook = nbformat.read(source, as_version=4)
    nbformat.validate(notebook)
    for cell in notebook.cells:
        if cell.cell_type == 'code':
            cell.outputs = []
            cell.execution_count = None
    # The source notebook remains unchanged; only this execution gets a private
    # output destination. No user CSV, key, cookie or network permission is added.
    notebook.cells.insert(0, nbformat.v4.new_code_cell(
        'SELLERHUB_OUTPUT_DIR = ' + repr(str(output)) + '\n'
    ))
    if engine == 'kernel':
        from nbclient import NotebookClient
        from jupyter_client import AsyncKernelManager
        with TemporaryDirectory(prefix='sellerhub-kernel-') as kernel_directory:
            manager = AsyncKernelManager(kernel_name='python3', transport=transport,
                ip=str(Path(kernel_directory) / 'kernel') if transport == 'ipc' else '127.0.0.1')
            client = NotebookClient(notebook, km=manager, timeout=timeout, kernel_name='python3',
                                    resources={'metadata': {'path': str(ROOT)}},
                                    allow_errors=False)
            client.execute(cleanup_kc=True)
    else:
        from IPython.core.interactiveshell import InteractiveShell
        from IPython.utils.capture import capture_output
        shell = InteractiveShell(user_ns={})
        execution_count = 0
        for cell in notebook.cells:
            if cell.cell_type != 'code':
                continue
            execution_count += 1
            with capture_output() as captured:
                result = shell.run_cell(cell.source, store_history=False)
            result.raise_error()
            cell.execution_count = execution_count
            cell.outputs = []
            for name, value in [('stdout', captured.stdout), ('stderr', captured.stderr)]:
                if value:
                    cell.outputs.append(nbformat.v4.new_output('stream', name=name, text=value))
            for item in captured.outputs:
                cell.outputs.append(nbformat.v4.new_output('display_data', data=item.data, metadata=item.metadata))
    code_cells = [cell for cell in notebook.cells[1:] if cell.cell_type == 'code']
    errors = [item for cell in code_cells for item in cell.outputs if item.output_type == 'error']
    if errors:
        raise RuntimeError('Notebook contains execution errors.')
    summary = {
        'notebook': source.name,
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'executed_code_cells': len(code_cells),
        'errors': len(errors),
        'verification': 'JUPYTER_KERNEL' if engine == 'kernel' else 'IN_PROCESS_IPYTHON',
        'kernel_transport': transport if engine == 'kernel' else None,
        'live_connection_verified': False,
        'files': sorted(path.name for path in output.iterdir() if path.is_file()
                        and path.suffix in ('.csv', '.json') and path.name != 'run-summary.json'),
    }
    (output / 'run-summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if save_executed:
        destination = Path(save_executed).resolve()
        if destination == source:
            raise ValueError('The executed output must use a different path from the source notebook.')
        destination.parent.mkdir(parents=True, exist_ok=True)
        nbformat.write(notebook, destination)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notebook', type=Path, default=ROOT / 'SellerHub-AI-v1.1.ipynb')
    parser.add_argument('--output-dir', type=Path, default=ROOT / 'validation-output')
    parser.add_argument('--timeout', type=int, default=180, help='Maximum seconds per cell in kernel mode')
    parser.add_argument('--save-executed', type=Path, help='Optional separate notebook with outputs')
    parser.add_argument('--transport', choices=['tcp', 'ipc'], default='tcp',
                        help='Use ipc on Unix environments that restrict local TCP sockets')
    parser.add_argument('--engine', choices=['python', 'kernel'], default='python',
                        help='python runs each cell in IPython without opening sockets')
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error('--timeout must be positive')
    run(args.notebook, args.output_dir, timeout=args.timeout, save_executed=args.save_executed,
        transport=args.transport, engine=args.engine)
