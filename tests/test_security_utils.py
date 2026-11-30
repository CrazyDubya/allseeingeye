import os
import pytest
from src.security.security_utils import SecurityUtils

def test_validate_path_traversal(tmp_path):
    """Test that validate_path correctly prevents sibling traversal vulnerabilities."""
    # Create base directory and sibling directory
    base_dir = tmp_path / "app" / "data"
    sibling_dir = tmp_path / "app" / "data2"
    base_dir.mkdir(parents=True, exist_ok=True)
    sibling_dir.mkdir(parents=True, exist_ok=True)

    # Create a file in the sibling directory
    sibling_file = sibling_dir / "test.txt"
    sibling_file.write_text("hello")

    # Path inside base dir should pass
    inside_file = base_dir / "inside.txt"
    inside_file.write_text("hello inside")
    is_valid, _ = SecurityUtils.validate_path(str(inside_file), str(base_dir))
    assert is_valid is True

    # Path in sibling dir should fail traversal check
    # Without commonpath fix, startswith("/app/data") would match "/app/data2/test.txt"
    is_valid, err = SecurityUtils.validate_path(str(sibling_file), str(base_dir))
    assert is_valid is False
    assert "is outside the base directory" in err

    # Path with symlink traversal should fail
    symlink_path = base_dir / "symlink_to_sibling"
    try:
        os.symlink(str(sibling_dir), str(symlink_path))
        is_valid, err = SecurityUtils.validate_path(str(symlink_path / "test.txt"), str(base_dir))
        assert is_valid is False
        assert "is outside the base directory" in err
    except OSError:
        # Skip if running in environment where symlink creation is not permitted
        pass

def test_validate_path_symlink_traversal(tmp_path):
    """Test that validate_path rejects a symlinked file that resolves outside base_dir."""
    base_dir = tmp_path / "app" / "base"
    base_dir.mkdir(parents=True, exist_ok=True)
    sensitive_file = tmp_path / "sensitive.txt"
    sensitive_file.write_text("secret")
    symlink_file = base_dir / "link.txt"
    os.symlink(str(sensitive_file), str(symlink_file))
    is_valid, err = SecurityUtils.validate_path(str(symlink_file), str(base_dir))
    assert is_valid is False
    assert "is outside the base directory" in err

def test_is_safe_file_content_malicious_patterns():
    """Test that is_safe_file_content correctly detects and rejects malicious patterns."""
    # Safe text
    is_safe, msg = SecurityUtils.is_safe_file_content("This is normal text with no issues.")
    assert is_safe is True
    assert msg == ""

    # Malicious eval pattern
    is_safe, msg = SecurityUtils.is_safe_file_content("result = eval('2 + 2')")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

    # Malicious os.system pattern
    is_safe, msg = SecurityUtils.is_safe_file_content("import os; os.system('rm -rf /')")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

    # Malicious os.system pattern with bypass (spaces)
    is_safe, msg = SecurityUtils.is_safe_file_content("import os; os . system('rm -rf /')")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

    # Malicious subprocess pattern with bypass (spaces)
    is_safe, msg = SecurityUtils.is_safe_file_content("import subprocess; subprocess . Popen(['ls'])")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

    # Multiline evasion pattern (shell commands)
    is_safe, msg = SecurityUtils.is_safe_file_content("`\nrm -rf /\n`")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

    # Multiline evasion pattern (script tags)
    is_safe, msg = SecurityUtils.is_safe_file_content("<script>\nalert(1);\n</script>")
    assert is_safe is False
    assert "Found potentially unsafe pattern" in msg

def test_is_safe_file_content_hidden_emojis():
    """Test that is_safe_file_content correctly detects and rejects text with emojis."""
    # With emoji
    is_safe, msg = SecurityUtils.is_safe_file_content("Hello 😊, how are you?")
    assert is_safe is False
    assert "Found and sanitized" in msg and "emojis that might contain hidden data" in msg


def test_box_drawing_and_plain_shapes_are_not_emojis():
    """Directory trees and plain geometric shapes must not be flagged or rewritten as emojis."""
    tree = "src/\n├── app.py\n│   └── x\n└── lib.py\n"
    assert SecurityUtils.sanitize_emojis(tree) == (tree, 0)
    assert SecurityUtils.sanitize_emojis("■ □ ▲ ─ █") == ("■ □ ▲ ─ █", 0)
    assert SecurityUtils.is_safe_file_content(tree) == (True, "")


def test_real_emojis_are_still_sanitized():
    text, count = SecurityUtils.sanitize_emojis("hi 🤫 ⚠ ▶ ◾ ok")
    assert count == 4 and "[EMOJI]" in text
