# Troubleshoot your lab connection

Open the running challenge and copy its current entry address. Starting a new lab
can change the address. Leave the existing lab running while you diagnose the
connection so you can keep your guest work.

| What you see | What to check |
| --- | --- |
| The instance is still preparing | Wait for **Your lab is running**. If it stays in preparation, tell your instructor when you started it. |
| The page loads but the lab address is unreachable | Confirm your course profile is connected in OpenVPN and that you are using the current address. Try the service and port listed in the exercise. |
| OpenVPN reports an existing route | Check for a second profile or another VPN using the same address range. Disconnect the duplicate from your VPN client and reconnect the course profile. |
| SSH or SCP asks for a password | Use the guest credentials or SSH key specified by the exercise. If the material leaves out the login method, ask your instructor. |
| SSH warns about the host key | Compare the fingerprint with the one supplied for that machine. If it is different, stop and confirm the current address and fingerprint with your instructor. |
| HTTPS warns about the certificate or a connection stalls | Use the hostname and CA supplied with the exercise. If requests still stall, ask your instructor to check the guest service and VPN path. |

On Linux, use `ip route get LAB_IP` with the actual address to see which
interface the operating system chose. If it selects another VPN, inspect the
active profiles in your VPN client. A failed ping can also mean the guest blocks
ICMP. Use the exercise's documented service to check access.

When asking for help, include the course and exercise, the time the problem
occurred, the address and port you used, and the error message. Remove
passwords, private keys, flags and VPN profile contents from logs and screenshots.
