"""Local screening only. All HTTP traffic goes to the disposable Spring test server."""
import csv
import json
from pathlib import Path
import subprocess
import argparse

CASES = {
    'detail100': ('distributed', ['-Dapp.observability.mode=detailed', '-Dapp.access-log.sample-percent=100']),
    'detail1': ('distributed', ['-Dapp.observability.mode=detailed']),
    'minimal100': ('distributed', ['-Dapp.observability.mode=minimal', '-Dapp.access-log.sample-percent=100']),
    'minimal1': ('distributed', ['-Dapp.observability.mode=minimal']),
    'standard1': ('distributed', []),
    **{f'pool{n}': ('distributed', [f'-Dspring.datasource.hikari.maximum-pool-size={n}'])
       for n in (4,8,12,16,20,24,32)},
    **{f'gate{n}': ('login-wave', ['-Dwave=1s', f'-Dapp.auth.admission.max-concurrent={n}',
          '-Dapp.auth.admission.enabled=true'] if n else ['-Dwave=1s']) for n in (0,1,2,3,4,6,8)},
    'mixed': ('mixed', []),
    'mixed3': ('mixed', ['-Dapp.auth.admission.enabled=true']),
    'skew': ('spread-storm', ['-Dskew=1']),
    'spread': ('spread-storm', []),
    'hot': ('hot-storm', []),
    'jwt': ('preauth', []),
}


WAVES = {f'wave{n}': ('login-wave', [f'-Dwave={n}s']) for n in (30,60,300,900)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    parser.add_argument('cases', nargs='*', default=list(CASES))
    parser.add_argument('--vus', type=int, default=100)
    parser.add_argument('--waves', action='store_true', help='Run 10,000 scheduled logins over four windows')
    args = parser.parse_args()
    if args.waves:
        args.cases = list(WAVES)
        args.vus = 10000
    repeats = 1 if args.waves else 3
    args.output.mkdir(parents=True)
    with (args.output/'trials.csv').open('w',newline='') as f:
        writer = csv.writer(f,lineterminator='\n')
        writer.writerow(['name','trial','vus','requests','rps','http95','http99','login95','enroll95',
                         'logins','busy','enrolled','failures','dropped'])
        for case in args.cases:
            mode, flags = (WAVES if args.waves else CASES)[case]
            print(case,flush=True)
            with (args.output/f'{case}.log').open('w') as log:
                subprocess.run(['mvn','-B','-ntp','-Dtest=HttpLoadTest','-Dk6=true',f'-Drepeats={repeats}',
                                '-DaccessLog=INFO','-DmeasureOverload=true',f'-Dmodes={mode}',f'-Dvus={args.vus}',
                                '-Dhold=4s',*flags,'test'],stdout=log,stderr=subprocess.STDOUT,check=True)
            for trial in range(1, repeats+1):
                m=json.loads(Path(f'target/k6-{mode}-{trial}.json').read_text())['metrics']
                def metric(key,prop='count'):
                    return m.get(key,{}).get(prop,0)
                writer.writerow([case,trial,args.vus,metric('http_reqs'),metric('http_reqs','rate'),
                    metric('http_req_duration','p(95)'),metric('http_req_duration','p(99)'),
                    metric('login_duration_ms','p(95)'),metric('enroll_duration_ms','p(95)'),
                    metric('login_success'),metric('login_overload'),metric('registrations_completed'),
                    metric('error_rate','passes'),metric('dropped_iterations')])
                f.flush()


if __name__ == '__main__':
    main()
