# Troubleshoot your lab connection

Start with the connection details on the running challenge page. The IP addresses
can change when you start a new instance.

| What you see | What to check |
| --- | --- |
| The instance is still preparing | Wait for the countdown and assigned addresses. If preparation stays stuck, send the challenge name and the time you started it to your instructor. |
| The website works, but the lab address is unreachable | Confirm your assigned OpenVPN profile is connected. Check that the route to the displayed address uses that tunnel. |
| OpenVPN reports an existing route | Check for a second profile or another VPN using the same address range. Disconnect the duplicate session from your client and reconnect your course profile. |
| SSH asks for a password | Use the account and credentials supplied for the challenge, or check whether it expects an SSH key. Ask your instructor if the exercise does not list the login method. |
| A TLS connection opens and then stalls | Use the hostname and CA supplied with the exercise. Ask your instructor to check the VPN path if even a small request stalls. |

When asking for help, include the exercise, time, connection method, and an error
message with credentials removed. Keep passwords, private keys, flags, and your
VPN profile out of screenshots and help requests.
