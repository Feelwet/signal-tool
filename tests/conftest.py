def pytest_configure(config):
    config.addinivalue_line("markers", "live_logs: tester mot de faktiske loggene (logs/). Kjøres etter pipelinen i nightly.yml, ikke i «Tests» før den, så nattjobben kan rette loggene selv.")
