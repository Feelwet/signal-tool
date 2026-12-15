def pytest_configure(config):
    config.addinivalue_line("markers", "live_logs: tester mot de faktiske loggene (logs/). Kjøres etter pipelinen i nightly.yml, ikke i «Tests» før den, så nattjobben kan rette loggene selv.")
    config.addinivalue_line(
        "markers", "prehook_local: pre-push-unntakets tester som trenger lokal tilstand (c380e2f, /workspace/space-mock). "
        "Velges bort bare i nightly.yml Tests; pre-push kjorer dem. Skal staa paa noeyaktig 2 tester.")
