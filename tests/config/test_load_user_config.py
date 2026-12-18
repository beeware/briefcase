from briefcase.config import load_user_config
from tests.utils import create_toml_file


def test_global_and_project_config(tmp_path, mock_global_user_config_path):
    """The global and project user configs are returned separately, global first."""
    create_toml_file(
        mock_global_user_config_path,
        {"iOS": {"device": "iPhone 15"}},
    )
    create_toml_file(
        tmp_path / "project" / ".briefcase" / "config.toml",
        {"iOS": {"device": "iPhone 16"}},
    )

    # The global user config comes first, so the project user can override it.
    assert load_user_config(tmp_path / "project") == [
        {"iOS": {"device": "iPhone 15"}},
        {"iOS": {"device": "iPhone 16"}},
    ]
