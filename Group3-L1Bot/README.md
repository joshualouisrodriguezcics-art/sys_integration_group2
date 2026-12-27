# Group 3 | Basic Chatbot for L1 Support Provisioning
System Integration and Architecture • IT26210

## Rehearse slides 5 to 7

Extract the ZIP. In the Group3 folder run `python bot.py` with Python 3.10 or newer. No credentials or packages are needed for simulation. Enter one line at a time, using straight double quotes. Use `!help` for syntax and `!quit` to exit. For a scripted run in Bash or Windows Command Prompt use `python bot.py < demo.txt`.

| Slide 6 command | What to point out |
| --- | --- |
| `!change1 GigabitEthernet1/0/1 "Uplink to Core"` | Read back the exact description on the approved port. |
| `!change2 Loopback10 10.10.10.1 255.255.255.255` | Create or update Loopback10. Check both address and mask. |
| `!change3 GigabitEthernet1/0/1 down` | Verify the shutdown setting. This checks administrative configuration, not connectivity. |

Repeat the third command to demonstrate that an identical request skips the edit. Use `!change3 GigabitEthernet1/0/1 up` to restore the simulated port. Try the invalid mask in demo.txt. Show the rejected operation in operations.log. The offline data resets on exit. Logs persist locally.

Run `python -m unittest -v` for 12 tests. Expected error logs come from simulated failures. The simulator exercises the command handler and XML edits. The tests mock Webex delivery. Neither checks compatibility with a particular router image.

## Live lab setup for GNS3 and CSR1000v

1. Use an isolated, approved Cisco IOS XE lab with NETCONF over SSH enabled on TCP 830, writable-running, lock support and Cisco-IOS-XE-native. Check `show ip interface brief` and trace the GNS3 management path. Identify the actual management port and a separate unused data port. The slide name is illustrative. For example, if GigabitEthernet1 carries management and GigabitEthernet2 is spare, set the variables below accordingly and use GigabitEthernet2 in both physical-port commands. The bot trusts these settings and cannot discover the management path. Stop if the path is uncertain. Reserve Loopback10 and its address exclusively for the demo. Record all original settings, confirm console access and obtain instructor approval before making changes. Use an account with read and edit rights to the relevant fields and verify the router SSH key with your lab administrator before placing it in SSH known_hosts for the management address and port 830.
2. Create a [Webex bot](https://developer.webex.com/create/docs/bots), add it to a private lab space and keep the token private. Use the Webex developer API's List Rooms and List Memberships to obtain the space id and authorized engineers' personId values. Use API IDs, not emails or browser URLs.
3. On Linux or macOS with Bash, run the following in the extracted directory. Replace example IDs and device details. Secrets entered at the prompts stay out of command history.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export ROOM_ID='your-space-id'
export SUPPORT_IDS='person-id-1,person-id-2'
export DEVICE_HOST='192.0.2.10'
export MGMT_PORT='GigabitEthernet1'
export LAB_PORT='GigabitEthernet2'
export DEVICE_USER='lab-operator'
read -rsp 'Webex token: ' WEBEX_TOKEN; echo
read -rsp 'Device password: ' DEVICE_PASSWORD; echo
export WEBEX_TOKEN DEVICE_PASSWORD
python bot.py --live
```

4. After the ready message, select the bot with a real @mention in the group space, then type a space and !help. Direct rooms use !help alone. Use the approved names returned by the bot. Never run demo.txt blindly against a live device. Confirm the results independently with `show running-config interface GigabitEthernet2` (substitute your lab port) and `show running-config interface Loopback10`. Stop with Ctrl+C and restore original settings from the console, including removal of a newly created test loopback if appropriate. Clear secrets with `unset WEBEX_TOKEN DEVICE_PASSWORD`.

## How the five steps work

1. Poll the designated Webex room over HTTPS. Ignore self messages, unauthorized senders and unrelated rooms.
2. Accept only the three predefined changes. Descriptions use 1 to 64 simple characters in quotes. IPv4 requires a unicast host address and contiguous dotted mask. Only the configured physical port and Loopback10 are supported.
3. Lock running, read the keyed interface and use ncclient edit-config with merge if required.
4. Read running again and compare the relevant values. Missing physical ports fail the initial read. A rejected edit, timeout or mismatch produces an error.
5. Reply in the same room. Review operations.log for timestamps, operations and outcomes. If a reply is missing, inspect running-config before retrying.

The lab bot polls the latest 100 matching messages every five seconds and skips those present at startup. Run one instance only. Commands sent while stopped or during heavy traffic can be missed. Duplicate tracking is in memory. Use a private low-volume room. Failed replies are logged locally. There is no automatic rollback or startup-config save. The state check assumes shutdown is absent for an enabled interface and visible when configured. Validate read access and this representation on your IOS XE release. Administrative state does not prove connectivity.

## Git and Jenkins

The ZIP includes setup history. To continue it from the extracted folder, run `git clone history.bundle ../Group3-work`. In the clone, replace origin with your team's remote using `git remote set-url origin YOUR_REPO_URL`. Each member should commit their own work on a branch and request review. Keep secrets outside Git. The setup commits are scaffolding, not student activity.

Create a Jenkins Pipeline from SCM using your team repository, main branch and Jenkinsfile. Use a Linux agent with Git, Python 3.10+, venv and package access. Build Now installs dependencies, checks the NETCONF import, runs offline tests and archives a ZIP on success. Live provisioning stays manual. Capture the real build result and commit ID.

## Suggested five-part team plan

| Stage | Owner | Evidence |
| --- | --- | --- |
| 1. Scope | Scrum lead | Agree on the three commands, lab boundaries and acceptance checks |
| 2. Plan | Recorder | Assign issues, estimates and a sprint review date |
| 3. Implement | Webex and network developers | Reviewed changes and Git history |
| 4. Test | Test lead | Jenkins log, denied sender check and failed verification test |
| 5. Demonstrate | Whole team | Redacted Webex replies, matching router output, restored settings and retrospective |

For two people, pair scrum with Webex and recording with NETCONF. Review each other's changes. For three or four, split roles and rotate test ownership. The project proposal summarizes the assessment. Confirm any additional evidence requirements with your instructor.

Technical references: [Webex messages](https://developer.webex.com/docs/api/v1/messages), [ncclient](https://github.com/ncclient/ncclient), [Cisco IOS XE programmability](https://www.cisco.com/c/en/us/td/docs/ios-xml/ios/prog/configuration/1713/b_1713_programmability_cg.html).
