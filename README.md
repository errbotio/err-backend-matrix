# Errbot Matrix Backend

A fully functional, modern Matrix backend for [Errbot](https://errbot.io/) built using `matrix-nio`.

## Features

- Connection to any Matrix homeserver via username/password or access token.
- Automatic acceptance of room invitations.
- Formatted messages (HTML/xhtml and markdown) sent and received natively.
- Full support for threaded replies using standard Matrix relations.
- Support for End-to-End Encryption (E2EE) using `matrix-nio`'s database storage.

## Requirements

- Python 3.12 or newer
- `errbot` >= 6.2.1
- `matrix-nio` >= 0.26.0

## Installation

### Using `pip` (entry point package)

Install directly inside your Errbot virtual environment:

```bash
pip install git+https://github.com/errbotio/err-backend-matrix.git
```

Errbot will automatically discover the backend via the `errbot.backend_plugins` entry point.

### Using `BOT_EXTRA_BACKEND_DIR`

Alternatively, clone this repository and point Errbot to it in your `config.py`:

```bash
git clone https://github.com/errbotio/err-backend-matrix.git
pip install "matrix-nio>=0.26.0"
```

Then set `BOT_EXTRA_BACKEND_DIR` in your Errbot `config.py`:

```python
BACKEND = "Matrix"
BOT_EXTRA_BACKEND_DIR = "/path/to/err-backend-matrix/src"
```

## Creating a Bot Account on Matrix

Errbot connects to the Matrix network using a standard Matrix user account. To set up an account for your bot:

1. **Register the User Account**:
   * Open a Matrix client such as [Element](https://app.element.io/).
   * Register a new account on your desired homeserver (e.g., `matrix.org` or a self-hosted instance).
   * Save the bot's full User ID (MXID, e.g., `@my_errbot:matrix.org`) and password.

2. **(Optional) Obtain an Access Token**:
   * If you prefer to authenticate using a login token rather than storing a plaintext password in `config.py`:
     * Log in to Element using the bot account.
     * Open **Settings** -> **Help & About** -> scroll down to the **Advanced** section and copy the **Access Token**.
     * Paste this token into the `BOT_IDENTITY` dictionary under the `token` key.

3. **Invite the Bot**:
   * Start a chat with the bot's MXID or invite the bot to a room. The backend is configured to automatically accept invites by default.

## Configuration

To use the Matrix backend, update your Errbot `config.py` file with the following settings:

```python
# Set the backend to 'Matrix'
BACKEND = "Matrix"

# Provide connection credentials and settings
BOT_IDENTITY = {
    # The Matrix homeserver URL
    "homeserver": "https://matrix.org",
    # The full Matrix user ID (MXID) of the bot
    "username": "@my_errbot:matrix.org",
    # Authentication (use either password OR token)
    "password": "my-secure-password",
    # 'token': 'syt_your_access_token_here...',
    # Optional settings:
    # 'device_id': 'ERRBOT_DEVICE',
    # 'ssl': True,
    # 'proxy': 'http://proxy.example.com:8080',
    # 'auto_join_on_invite': True,
    # To enable End-to-End Encryption (E2EE), provide a path for the database store:
    # 'store_path': '/path/to/errbot/matrix_store'
}
```

### End-to-End Encryption (E2EE) Support

To use End-to-End Encryption in rooms, you must:

1. Ensure the `matrix-nio` E2EE extras and any required system libraries (such as `libolm` if required by your `matrix-nio` version) are installed: `pip install "matrix-nio[e2e]"`.
2. Specify a `'store_path'` inside `BOT_IDENTITY` in `config.py` where `matrix-nio` can store its encryption keys.

## Identifiers

`build_identifier()` and `query_room()` support the following Matrix identifier formats:

- **Person (`MatrixPerson`):** `@user:server`
- **Room (`MatrixRoom`):** `!roomid:server` or `#alias:server`
- **Room Occupant (`MatrixRoomOccupant`):** `!roomid:server/@user:server` or `#alias:server/@user:server`

## Running the Bot

Start Errbot normally:

```bash
errbot
```

## Testing & Development

Requires Python 3.12 or newer.

1. Create a virtual environment and install the backend with development dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install ".[dev]"
   ```

2. Run the test suite:

   ```bash
   pytest -v
   ```

3. Run linting, import sorting, and formatting checks (or install the git pre-commit hook):

   ```bash
   ruff check .
   ruff format --check .
   ```

   To run checks automatically before every commit:

   ```bash
   pre-commit install
   pre-commit run --all-files
   ```
