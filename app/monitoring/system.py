import psutil

import platform

import time


def system_metrics():

    return {

        "cpu_percent": psutil.cpu_percent(),

        "memory_percent": psutil.virtual_memory().percent,

        "disk_percent": psutil.disk_usage("/").percent,

        "boot_time": time.ctime(psutil.boot_time()),

        "platform": platform.platform()

    }
