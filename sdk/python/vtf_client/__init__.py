"""Visual Task Factory client: run vision-model evaluations from scripts and CI.

    from vtf_client import Client
    vtf = Client("https://vtf.example.com", token="vtf_...")
    run = vtf.wait(vtf.start_run(task_set=12, connections=[3])["id"])
    print(vtf.summary(run["id"])["overall"])
"""

from vtf_client.client import Client, VTFError
from vtf_client.gate import Report, evaluate

__all__ = ["Client", "Report", "VTFError", "evaluate"]
__version__ = "0.1.0"
