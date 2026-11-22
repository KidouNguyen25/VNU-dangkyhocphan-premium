# A single nginx process fronts both variants to keep proxy overhead comparable.
sh("apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq nginx > /dev/null")
cpus = sorted(os.sched_getaffinity(0))[:4]
assert len(cpus) == 4
