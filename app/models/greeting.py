def make_greeting(name, times=1):
    return f"Hello {name}! " * min(times, 100)
