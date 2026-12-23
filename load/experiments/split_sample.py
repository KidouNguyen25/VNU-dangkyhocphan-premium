import psutil
from types import SimpleNamespace

class JavaSampler:
    def __init__(self):
        self.processes = [psutil.Process(proc.pid) for proc in processes if proc is not proxy]

    def cpu_percent(self, interval):
        return sum(proc.cpu_percent(interval) for proc in self.processes)

    def memory_info(self):
        return SimpleNamespace(rss=sum(proc.memory_info().rss for proc in self.processes))

def java_sampler():
    return JavaSampler()
