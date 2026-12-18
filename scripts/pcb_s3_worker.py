"""Execute the unchanged p3 physical/Gerber check functions on an isolated snapshot."""
import contextlib
import io
import json
from pathlib import Path
import sys
import zipfile


def main():
    work = Path(sys.argv[1]).resolve()
    if sys.argv[2] == 'dependencies':
        sys.path.insert(0, str(Path(sys.argv[3]).resolve()))
        import numpy, shapely, gerbonara
        versions = {'python': sys.version.split()[0], 'numpy': numpy.__version__, 'shapely': shapely.__version__,
                    'gerbonara': getattr(gerbonara, '__version__', '1.5.0')}
        (work / 'runtime-versions.json').write_text(json.dumps(versions, indent=2), encoding='utf-8')
        print(json.dumps(versions));return 0
    sys.path.insert(0, str(work / 'scripts'))
    from verify_module import verify, NETWORKS, COUNTS, number
    circuit = work / 'dist/circuits/05-claw2-button-led-module/circuit.json'
    if sys.argv[2] == 'verify':
        report = verify(json.loads(circuit.read_text(encoding='utf-8')))
        (work / 'verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report))
        return 0 if report['passed'] else 1
    if sys.argv[2] != 'copper':
        raise ValueError('Unknown check stage')
    sys.path.insert(0, str(Path(sys.argv[3]).resolve()))
    import review_module_copper as review
    review.CIRCUIT, review.REVIEW = circuit, work / 'review'
    review.NETWORKS, review.COUNTS, review.number = NETWORKS, COUNTS, number
    gerbers = review.REVIEW / 'gerbers';gerbers.mkdir(parents=True)
    with zipfile.ZipFile(circuit.parent / 'module-gerbers.zip') as bundle:
        if bundle.testzip() is not None:
            raise ValueError('Invalid Gerber archive')
        for name in ['F_Cu.gbr', 'B_Cu.gbr', 'F_SilkScreen.gbr', 'F_Mask.gbr']:
            candidates = [n for n in bundle.namelist() if Path(n).name == name]
            if len(candidates) != 1:
                raise ValueError('Missing or ambiguous Gerber layer: ' + name)
            if bundle.getinfo(candidates[0]).file_size > 32 * 1024 * 1024:
                raise ValueError('Gerber layer too large')
            (gerbers / name).write_bytes(bundle.read(candidates[0]))
    with contextlib.redirect_stdout(io.StringIO()):
        review.main()
        sys.argv.append('--current')
        review.self_test()
    report = json.loads((review.REVIEW / 'gerber-copper-review.json').read_text())
    passed = (report['connectivity_passed'] is True and report['physical_ports_checked'] == 82
              and not report['missing_pad_probes'] and not report['opens'] and not report['shorts']
              and report['silkscreen_over_soldermask_openings_area_mm2'] == 0
              and report['silkscreen_outside_board_area_mm2'] == 0
              and all(v == 0 for v in report['copper_outside_board_area_mm2'].values())
              and all(v == 0 for v in report['antenna_keepout_copper_area_mm2'].values()))
    print(json.dumps({'selected_gerber_checks_passed': passed, **report}))
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
