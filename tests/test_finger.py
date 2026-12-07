import importlib.util
import os
import sys
import tempfile
import pytest

# Import finger module from the given path
spec = importlib.util.spec_from_file_location("finger", "tools/fingers/finger.py")
finger = importlib.util.module_from_spec(spec)
sys.modules["finger"] = finger
spec.loader.exec_module(finger)


def test_default_url():
    # When no --api-base is provided, the URL should be the OpenRouter one
    # We'll test by checking the default argument value
    # But we can also test by creating a minimal argument parser and seeing what URL is built.
    # However, we can test the logic directly: the default api_base is "https://openrouter.ai/api/v1"
    # and the URL is that base + "/chat/completions"
    # We'll test the post function? Actually, we can test the argument parsing.
    # Let's just check the default value of the argument.
    # We'll create a temporary ArgumentParser and parse an empty list of args.
    # But note: the ArgumentParser is inside main. We'll extract the parser creation? 
    # Instead, we can test by calling main with mocked args? That's heavy.
    # Alternatively, we can test the logic that computes the URL from the args.
    # We'll do a unit test on the logic: we'll set args.api_base to default and compute url.
    # Since we don't have access to the args object easily, we'll test via the main function but with monkeypatched argv.
    # However, the requirement is to test default URL is the openrouter one.
    # We'll test by checking the constant? But we removed the constant.
    # Let's test by mocking sys.argv and capturing the URL used in post.
    # We'll do that in another test with monkeypatch.
    pass  # We'll test via other means.


def test_api_base_trailing_slash(monkeypatch):
    # Test that if --api-base is given with a trailing slash, the URL still ends with one slash before chat/completions
    # We'll mock post to capture the URL and verify it's correct.
    captured = {}
    def mock_post(url, body, key, timeout):
        captured['url'] = url
        # Return a dummy response
        return {"choices": [{"message": {"content": "test"}}]}
    monkeypatch.setattr(finger, "post", mock_post)
    # We'll run main with specific args and a dummy task.
    # We'll need to set up a temporary directory for --dir and a task file.
    with tempfile.TemporaryDirectory() as tmpdir:
        workdir = pathlib.Path(tmpdir)
        # Create a dummy task file
        task_file = workdir / "task.txt"
        task_file.write_text("test task")
        # We'll call main with argv: --model test --dir <tmpdir> --task @task.txt --api-base http://example.com/v1/
        # We'll also need to provide a key file or set env var.
        # We'll set the environment variable for the key.
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        # We'll also need to avoid reading from the default key file; we can set --key-file to a non-existent file? 
        # But read_key will first check env var, so it will use the env var and not read the file.
        # So we can set --key-file to anything.
        test_argv = [
            "finger.py",
            "--model", "test",
            "--dir", str(workdir),
            "--task", f"@{task_file}",
            "--api-base", "http://example.com/v1/",
            "--http-timeout", "1",  # to avoid hanging
        ]
        monkeypatch.setattr(sys, "argv", test_argv)
        # We'll catch SystemExit because main will exit after printing? Actually main returns 0 and we call sys.exit.
        # We'll let it run and then check captured URL.
        try:
            finger.main()
        except SystemExit:
            pass
        # Check that the URL is correct: base without trailing slash + "/chat/completions"
        expected = "http://example.com/v1/chat/completions"
        assert captured.get('url') == expected


def test_read_key_prefers_env_var(monkeypatch, tmp_path):
    # Create a key file with content
    key_file = tmp_path / "key.env"
    key_file.write_text("OPENROUTER_API_KEY=file-key\n")
    # Set environment variable to a different value
    monkeypatch.setenv("OPENROUTER_API_KEY", "env-key")
    # Call read_key with env_name="OPENROUTER_API_KEY" (default)
    result = finger.read_key(key_file, "OPENROUTER_API_KEY")
    assert result == "env-key"


def test_read_key_reads_from_file(monkeypatch, tmp_path):
    # No env var set
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    key_file = tmp_path / "key.env"
    key_file.write_text("OPENROUTER_API_KEY=file-key\n")
    result = finger.read_key(key_file, "OPENROUTER_API_KEY")
    assert result == "file-key"


def test_read_key_exits_when_name_missing(tmp_path):
    key_file = tmp_path / "key.env"
    key_file.write_text("OTHER_KEY=value\n")
    # Expect SystemExit
    with pytest.raises(SystemExit):
        finger.read_key(key_file, "OPENROUTER_API_KEY")


def test_post_sends_bearer_header(monkeypatch):
    # Mock urllib.request.urlopen to capture the request
    class MockResponse:
        def __init__(self, data):
            self.data = data
        def read(self):
            return self.data.encode()
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
    def mock_urlopen(req, timeout=None):
        # Check that the URL is correct and headers contain Authorization
        assert req.full_url == "https://example.com/chat/completions"
        assert req.headers.get("Authorization") == "Bearer test-key"
        assert req.headers.get("Content-Type") == "application/json"
        # Return a mock response
        return MockResponse('{"choices": [{"message": {"content": "test"}}]}')
    monkeypatch.setattr(finger.urllib.request, "urlopen", mock_urlopen)
    # Call post
    result = finger.post("https://example.com/chat/completions", {"test": "body"}, "test-key", 5)
    assert result["choices"][0]["message"]["content"] == "test"


# Additional test: default URL when no flags
def test_default_api_base_and_key_env(monkeypatch):
    # We'll test that the default arguments are as expected by checking the parser defaults.
    # We can create a parser by replicating the one in main? Instead, we can import the parser from the module?
    # Since the parser is local to main, we'll do a different approach: we'll run main with minimal args and mock post to see what URL is used.
    captured = {}
    def mock_post(url, body, key, timeout):
        captured['url'] = url
        return {"choices": [{"message": {"content": "test"}}]}
    monkeypatch.setattr(finger, "post", mock_post)
    with tempfile.TemporaryDirectory() as tmpdir:
        workdir = pathlib.Path(tmpdir)
        task_file = workdir / "task.txt"
        task_file.write_text("test")
        monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
        test_argv = [
            "finger.py",
            "--model", "test",
            "--dir", str(workdir),
            "--task", f"@{task_file}",
            # No --api-base, no --key-env
            "--http-timeout", "1",
        ]
        monkeypatch.setattr(sys, "argv", test_argv)
        try:
            finger.main()
        except SystemExit:
            pass
        # Default API base is "https://openrouter.ai/api/v1", so URL should be that + "/chat/completions"
        expected = "https://openrouter.ai/api/v1/chat/completions"
        assert captured.get('url') == expected