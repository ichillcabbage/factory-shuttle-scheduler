#!/usr/bin/env python
"""查找可用的端口"""
import socket

def find_available_port(start_port=8000, max_attempts=10):
    """查找可用端口"""
    for port in range(start_port, start_port + max_attempts):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(1)
        try:
            result = sock.connect_ex(('127.0.0.1', port))
            if result != 0:
                return port
        finally:
            sock.close()
    return None

if __name__ == "__main__":
    port = find_available_port()
    if port:
        print(f"可用端口: {port}")
    else:
        print("未找到可用端口")