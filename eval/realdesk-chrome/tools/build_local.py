from local_a import tasks_a, SOL as SA
from local_b import tasks_b, SOL as SB
SOL = {**SA, **SB}
def local_tasks():
    return tasks_a() + tasks_b()
