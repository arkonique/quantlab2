"""Install and verify a built Windows wheel offline, outside its source checkout.

This checks native core features and retained resources. It does not install the
optional solver extras or exercise live providers, brokers, GUI, or Docker.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
import hashlib
import importlib.metadata
import importlib.util
import inspect
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import venv


@contextmanager
def _restore_working_directory():
    previous = Path.cwd()
    try:
        yield
    finally:
        from quantlab import native
        native._close_daemon()
        os.chdir(previous)


def _installed_probe(proof_path, original_checkout):
    installed_prefix = Path(sys.prefix).resolve()
    provider_requests = []
    checkout_reads = []
    vault_calls = []

    def audit(event, args):
        if event in {'socket.connect', 'socket.getaddrinfo'}:
            provider_requests.append(event)
            raise AssertionError('No network requests are allowed in installed-wheel QA')
        if event == 'open' and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).resolve()
            if p.is_relative_to(original_checkout) and not p.is_relative_to(installed_prefix) and p != proof_path:
                checkout_reads.append(str(p))
                raise AssertionError('An installed operation attempted to read the source checkout')

    sys.addaudithook(audit)
    import quantlab
    from quantlab import native, custom_nodes, python_to_cpp, vault, sdk_protocol as wire
    from quantlab.platform_api import PlatformClient
    from quantlab.service import Service
    from quantlab.store import ROOT
    from quantlab.resources import bundle_root

    def reject_vault(*args, **kwargs):
        vault_calls.append(True)
        raise AssertionError('No credential vault writes are allowed in installed-wheel QA')
    vault._crypt = reject_vault

    assert Path(quantlab.__file__).resolve().is_relative_to(installed_prefix)
    assert importlib.metadata.version('quantlab2') == quantlab.__version__
    assert ROOT == bundle_root() and ROOT.is_relative_to(installed_prefix) and ROOT.name == '_bundle'
    marker = json.loads((ROOT / 'python-bundle.json').read_text())
    for relative, expected in marker['files'].items():
        actual = (ROOT / relative).resolve()
        assert actual.is_relative_to(ROOT)
        assert hashlib.sha256(actual.read_bytes()).hexdigest() == expected, relative
    for source in Path(quantlab.__file__).parent.glob('*.py'):
        assert source.read_bytes() == (ROOT / 'quantlab' / source.name).read_bytes(), source.name

    proof = {'schema':'quantlab2.installed-wheel-qa.v1','package_version':quantlab.__version__,
        'python_version':sys.version.split()[0], 'installed_prefix':str(installed_prefix),
        'module_file':str(Path(quantlab.__file__).resolve()), 'resource_root':str(ROOT),
        'bundle_manifest_files_verified':len(marker['files']), 'all_source_snapshot_bytes_match':True,
        'installation_mode':'pip --no-index --no-deps into isolated venv',
        'optional_solver_dependencies':{name:importlib.util.find_spec(name) is not None for name in ('numpy','scipy')},
        'docker_executed':False}
    with tempfile.TemporaryDirectory(prefix='quantlab-installed-wheel-qa-') as tmp, _restore_working_directory():
        outside = Path(tmp).resolve()
        assert not outside.is_relative_to(original_checkout)
        os.chdir(outside)
        home = outside / 'state'
        os.environ['QUANTLAB_HOME'] = str(home)
        os.environ['QUANTLAB_DISABLE_TOASTS'] = '1'
        client = PlatformClient(home)
        version = native.run('version')
        assert version['version'] == quantlab.__version__
        pricing = native.run('pricing', {'spot':100.,'strike':100.,'rate':.05,'dividend':0.,'volatility':.2,'maturity':1.,'option':'call'})
        assert abs(pricing['price'] - 10.450583572185565) < 1e-9
        bootstrap = client.run_stats_step({'op':'block_bootstrap','series':[.01,-.02,.03,.005,-.01,.025,.007,-.006],
            'params':{'method':'stationary','statistic':'mean','block_length':3,'n_resamples':499,'confidence':.95,'periods_per_year':252,'seed':42}})
        assert bootstrap['inference_available'] and len(bootstrap['replicates']['values']) == 499
        assert abs(bootstrap['estimate'] - .005125) < 1e-12
        ops = client.operations()
        names = [item['name'] for item in ops['operations']]
        assert len(names) == len(set(names)) == 149
        service_names = {name for name,value in vars(Service).items() if not name.startswith('_') and inspect.isfunction(value)}
        assert set(ops['service_operations']) == service_names
        for item in ops['operations']:
            if item['name'] not in {'sdk.capabilities','operations'}:
                assert callable(getattr(client,item['name']))
        assert len(client.catalog()) == 140 and len(client.methods()) == 60
        manuals = client.manual_pdfs()
        assert len(manuals) == 8 and all(item['available'] for item in manuals)
        pdfs = {}
        for manual in manuals:
            filename, data = client.manual_pdf(manual['id'])
            assert data.startswith(b'%PDF-')
            assert wire.decode_value(wire.encode_value((filename,data))) == (filename,data)
            pdfs[manual['id']] = {'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        graph_path = ROOT / 'examples/strategy_testing/qqq_shy_mean_evidence.graph.json'
        imported = client.import_graph(json.loads(graph_path.read_text()))
        receipt = imported['receipt']
        run = client.graph_run({'graph_id':receipt['graph_id'],'revision':receipt['revision'],'expected_receipt_hash':receipt['receipt_hash']})
        assert run['status'] == 'completed', run
        workflow = client.workflow(run['workflow_id'])
        assert all(step['status'] == 'completed' for step in workflow['steps'])
        replay_program = "\n".join([
            "import json,sys;from quantlab.service import Service",
            "sys.addaudithook(lambda event,args:(_ for _ in ()).throw(AssertionError('network forbidden')) if event in {'socket.connect','socket.getaddrinfo'} else None)",
            "r=Service(sys.argv[1]).reproduce_pipeline(sys.argv[2]);assert r['matches'];assert r['provider_requests']==0;print(json.dumps({'matches':r['matches'],'steps':len(r['steps']),'provider_requests':r['provider_requests']}))"])
        replay = subprocess.run([sys.executable,'-I','-c',replay_program,str(home),run['workflow_id']],cwd=outside,capture_output=True,text=True,timeout=180)
        assert replay.returncode == 0, replay.stderr
        cold = json.loads(replay.stdout)
        source = "\n".join([
            "def sum_squares(values: list[float], scale: float = 1.0) -> float:",
            "    total = 0.0", "    for value in values:",
            "        total += value * value", "    return total * scale", ""])
        discovered, errors = custom_nodes.discover('installed_sum_squares.py',source)
        assert not errors and len(discovered)==1
        status = python_to_cpp.compiler_status()
        compiled = client.execute_compiled_custom_node({'definition':discovered[0],'inputs':{'values':[1.5,-2.,3.25],'scale':2.}})
        assert abs(compiled['outputs']['result'] - 33.625) < 1e-12
        if status['msvc_cpp20_available']:
            assert compiled['execution_tier'] == 'python_transpiled_cpp20'
            again = client.execute_compiled_custom_node({'definition':discovered[0],'inputs':{'values':[1.5,-2.,3.25],'scale':2.}})
            assert again['cached'] and again['outputs'] == compiled['outputs']
        frames = [{'protocol':wire.PROTOCOL,'id':'capabilities','method':'sdk.capabilities'},
                  {'protocol':wire.PROTOCOL,'id':'catalog','method':'catalog'},
                  {'protocol':wire.PROTOCOL,'id':'pdf','method':'manual_pdf','args':['strategy_testing']}]
        host = subprocess.run([sys.executable,'-I','-m','quantlab.sdk_host','--home',str(outside/'host-state')],
            input=b'\n'.join(wire.dumps(frame) for frame in frames)+b'\n',capture_output=True,cwd=outside,timeout=60)
        assert host.returncode == 0 and host.stderr == b''
        replies = [wire.loads(line) for line in host.stdout.splitlines()]
        assert len(replies)==3 and all(reply['ok'] and reply['protocol']==wire.PROTOCOL for reply in replies)
        assert len(wire.decode_value(replies[0]['result'])['operations'])==149
        assert len(wire.decode_value(replies[1]['result']))==140
        host_pdf=wire.decode_value(replies[2]['result'])
        assert isinstance(host_pdf,tuple) and host_pdf[1].startswith(b'%PDF-')
        assert hashlib.sha256(host_pdf[1]).hexdigest()==pdfs['strategy_testing']['sha256']
        console = installed_prefix/'Scripts/quantlab2.exe'
        cli_environment = dict(os.environ, PYTHONUTF8='0', PYTHONIOENCODING='cp1252')
        cli = subprocess.run([str(console),'--home',str(outside/'cli-state'),'catalog'],cwd=outside,capture_output=True,env=cli_environment,timeout=60)
        assert cli.returncode==0, f"Installed console exited {cli.returncode}: {cli.stderr.decode('utf-8', errors='replace')[-2000:]}"
        assert len(json.loads(cli.stdout.decode('utf-8', errors='strict')))==140
        proof.update(native_version=version,pricing_reference=pricing['price'],bootstrap={'estimate':bootstrap['estimate'],'replicates':499},
            catalog_sources=140,native_methods=60,public_api_operations=149,all_api_signatures_discoverable=True,
            manual_pdfs=pdfs,console_script_catalog=True,console_utf8_under_cp1252_environment=True,example={'file':graph_path.name,'graph_id':run['graph_id'],'workflow_id':run['workflow_id'],'steps':len(workflow['steps']),'completed':True,'cold_replay':cold},
            custom_node={'msvc_available':status['msvc_cpp20_available'],'tier':compiled['execution_tier'],'outputs':compiled['outputs'],'cache_verified':bool(status['msvc_cpp20_available'])},
            sdk_host={'protocol':wire.PROTOCOL,'frames':3,'binary_pdf_roundtrip':True,'stderr_empty':True},
            provider_requests_attempted=len(provider_requests),checkout_reads_attempted=len(checkout_reads),vault_calls=len(vault_calls),cwd_outside_checkout=True)
        native._close_daemon()
        os.chdir(installed_prefix)
    assert not provider_requests and not checkout_reads and not vault_calls
    proof_path.write_text(json.dumps(proof,indent=2))
    return proof


def _version(root):
    tree = ast.parse((root / "quantlab/__init__.py").read_text(encoding="utf-8"))
    for statement in tree.body:
        if isinstance(statement, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "__version__" for target in statement.targets):
            value = ast.literal_eval(statement.value)
            if isinstance(value, str) and value:
                return value
    raise RuntimeError("The package version is unavailable")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, help="Directory containing the built wheel")
    parser.add_argument("--output", type=Path, required=True, help="JSON validation report")
    parser.add_argument("--installed-probe", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--checkout-root", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parents[1]
    if args.installed_probe:
        if args.checkout_root is None:
            parser.error("The internal installed probe requires its source-root boundary")
        _installed_probe(args.output.resolve(), args.checkout_root.resolve())
        return 0
    if args.directory is None:
        parser.error("--directory is required")
    if os.name != "nt" or platform.machine().lower() not in {"amd64", "x86_64"}:
        parser.error("This package verification requires Windows x64 with AVX2")
    version = _version(root)
    wheel = args.directory.resolve() / ("quantlab2-" + version + "-py3-none-win_amd64.whl")
    if not wheel.is_file():
        parser.error("The current-version Windows x64 wheel is missing")
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="quantlab-module-install-") as temporary:
        directory = Path(temporary).resolve()
        environment = directory / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / "Scripts/python.exe"
        install = subprocess.run([str(python), "-I", "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
                                 cwd=directory, capture_output=True, text=True, timeout=180)
        if install.returncode:
            raise RuntimeError("Offline wheel installation failed: " + install.stderr[-4000:])
        probe = directory / "installed-proof.json"
        validation = subprocess.run([str(python), "-I", str(Path(__file__).resolve()), "--installed-probe",
                                     "--checkout-root", str(root), "--output", str(probe)],
                                    cwd=directory, capture_output=True, text=True, timeout=600)
        if validation.returncode:
            raise RuntimeError("Installed-wheel validation failed: " + validation.stderr[-6000:])
        proof = json.loads(probe.read_text(encoding="utf-8"))
        proof["wheel"] = {"file": wheel.name, "bytes": wheel.stat().st_size,
                          "sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()}
        proof["acceptance_scope"] = {
            "executed": "Offline native core, real retained-data graph execution and cold replay, binary resources, installed CLI and local SDK transport.",
            "public_api_149": "All 149 declarations and applicable callable bindings checked; provider and destructive operations were not executed.",
            "custom_cpp20_executed": proof["custom_node"]["msvc_available"],
            "external_prerequisites": ["Windows x64 AVX2", "Python >=3.12", "MSVC C++20 Build Tools for native custom-node compilation"],
            "not_executed": ["NumPy 2.5.4 + SciPy 1.18.1 solver/full extra installation and HiGHS solves",
                             "Docker Linux-container research jobs", "Interactive GUI, live providers, broker sign-in/MFA and Windows notifications"]}
        output.write_text(json.dumps(proof, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "wheel": wheel.name, "proof": str(output),
                      "native_methods": 60, "api_operations": 149, "example_steps": proof["example"]["steps"],
                      "custom_tier": proof["custom_node"]["tier"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
