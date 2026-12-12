import os

def env_int(name, fallback):
    return int(os.environ.get(name, fallback))

FORCE = env_int("CTX_FORCE_AT", 300000)
