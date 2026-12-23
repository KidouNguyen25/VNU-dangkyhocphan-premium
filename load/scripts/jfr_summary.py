"""Aggregate inclusive CPU samples without persisting stacks or runtime arguments."""
import json
import subprocess
import sys

events = subprocess.check_output(
    ['jfr', 'print', '--events', 'jdk.ExecutionSample', '--stack-depth', '64', sys.argv[1]],
    text=True).split('jdk.ExecutionSample {')[1:]
if not events:
    raise ValueError('No execution samples')
packages = ['org.springframework.security.crypto.bcrypt.', 'com.fasterxml.jackson.',
            'org.postgresql.', 'vn.edu.vnu.registration.', 'com.zaxxer.hikari.',
            'io.micrometer.', 'vn.edu.vnu.registration.auth.JwtTokenGateway', 'org.apache.catalina.', 'ch.qos.logback.']
print(json.dumps({'samples': len(events), 'inclusive': {
    name: sum(name in sample for sample in events) for name in packages
}}, indent=2))
