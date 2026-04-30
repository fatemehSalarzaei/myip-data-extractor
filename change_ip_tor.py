import socket
import time
import requests

TOR_SOCKS = "socks5h://127.0.0.1:9050"
CONTROL_HOST = "127.0.0.1"
CONTROL_PORT = 9051
CONTROL_PASSWORD = "123456"  # اگر در torrc ست کردی

INTERVAL = 30  # 1 minutes


def get_ip():
    try:
        proxies = {
            "http": TOR_SOCKS,
            "https": TOR_SOCKS,
        }
        ip = requests.get("https://api.ipify.org", proxies=proxies, timeout=10).text
        return ip
    except Exception as e:
        return f"Error: {e}"


def renew_tor_ip():
    with socket.create_connection((CONTROL_HOST, CONTROL_PORT)) as s:
        # Authenticate
        s.sendall(f'AUTHENTICATE "{CONTROL_PASSWORD}"\r\n'.encode())
        resp = s.recv(1024)

        if b"250" not in resp:
            raise RuntimeError(f"Auth failed: {resp}")

        # Send NEWNYM signal
        s.sendall(b"SIGNAL NEWNYM\r\n")
        resp = s.recv(1024)

        if b"250" not in resp:
            raise RuntimeError(f"NEWNYM failed: {resp}")

        s.sendall(b"QUIT\r\n")


def main():
    while True:
        print("Old IP:")
        print(get_ip())

        print("\nRotating...")
        try:
            renew_tor_ip()
        except Exception as e:
            print("Error rotating IP:", e)

        time.sleep(10)

        print("\nNew IP:")
        print(get_ip())

        print(f"\n--- Waiting {INTERVAL} s ---\n")
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()