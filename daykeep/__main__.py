"""Run with python -m daykeep."""
import argparse
import os
import uvicorn


def main():
    parser = argparse.ArgumentParser(description="Daykeep local personal automation app")
    parser.add_argument("--host", default=os.environ.get("DAYKEEP_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", os.environ.get("DAYKEEP_PORT", "8096"))))
    parser.add_argument("--data-dir", default=os.environ.get("DAYKEEP_DATA_DIR"))
    parser.add_argument("--no-worker", action="store_true", help="Disable background reminders and watches")
    parser.add_argument("--allow-remote-setup", action="store_true", help="Explicitly permit first-time setup over the network")
    args = parser.parse_args()
    if args.allow_remote_setup:
        os.environ["DAYKEEP_ALLOW_REMOTE_SETUP"] = "1"
    from .app import create_app
    uvicorn.run(create_app(args.data_dir, not args.no_worker), host=args.host, port=args.port, proxy_headers=False)


if __name__ == "__main__":
    main()
