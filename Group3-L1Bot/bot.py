"""IT26210 Webex provisioning bot. Only --live can contact external systems."""
import argparse
from contextlib import nullcontext
import json
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import logging
import ipaddress
from dataclasses import dataclass

NC = "urn:ietf:params:xml:ns:netconf:base:1.0"
XE = "http://cisco.com/ns/yang/Cisco-IOS-XE-native"
ET.register_namespace("nc", NC)
ET.register_namespace("xe", XE)
NS = {"x": XE}
DEMO_PORT = "GigabitEthernet1/0/1"
PORT = r"GigabitEthernet(?:0|[1-9][0-9]*)(?:/(?:0|[1-9][0-9]*))*"
LOG = logging.getLogger("provisioning")


def help_text(port):
    return (f'!change1 {port} "Uplink to Core"\n'
            '!change2 Loopback10 10.10.10.1 255.255.255.255\n'
            f'!change3 {port} down  (or up)')


def approved_port(port, management):
    if not re.fullmatch(PORT, port) or not re.fullmatch(PORT, management) or port == management:
        raise ValueError("Set distinct physical lab and management GigabitEthernet ports.")
    return port


@dataclass(frozen=True)
class Change:
    action: str
    kind: str
    number: str
    value: str

    @property
    def target(self):
        return self.kind + self.number


def parse(command, port):
    m = re.fullmatch(r'!change1 +(\S+) +"([A-Za-z0-9][A-Za-z0-9 ._:/-]{0,63})"', command)
    if m and m[1] == port and m[2] == m[2].strip():
        return Change("description", "GigabitEthernet", port.removeprefix("GigabitEthernet"), m[2])
    m = re.fullmatch(r"!change2 +Loopback10 +([0-9.]+) +([0-9.]+)", command)
    if m:
        ip = ipaddress.IPv4Address(m[1])
        network = ipaddress.IPv4Network(f"{ip}/{m[2]}", strict=False)
        if (m[2] != str(network.netmask) or network.prefixlen == 0 or
                ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or
                int(ip) >> 24 == 0 or (network.prefixlen < 31 and
                ip in (network.network_address, network.broadcast_address))):
            raise ValueError
        return Change("ipv4", "Loopback", "10", f"{ip} {network.netmask}")
    m = re.fullmatch(r"!change3 +(\S+) +(up|down)", command)
    if m and m[1] == port:
        return Change("state", "GigabitEthernet", port.removeprefix("GigabitEthernet"), m[2])
    raise ValueError


def child(parent, name, text=None):
    node = ET.SubElement(parent, f"{{{XE}}}{name}")
    node.text = text
    return node


def subtree(change, edit=False):
    native = ET.Element(f"{{{XE}}}native")
    entry = child(child(native, "interface"), change.kind)
    child(entry, "name", change.number)
    if not edit:
        return ET.tostring(native, encoding="unicode")
    if change.action == "description":
        child(entry, "description", change.value)
    elif change.action == "ipv4":
        address, mask = change.value.split()
        primary = child(child(child(entry, "ip"), "address"), "primary")
        child(primary, "address", address)
        child(primary, "mask", mask)
    else:
        shutdown = child(entry, "shutdown")
        if change.value == "up":
            shutdown.set(f"{{{NC}}}operation", "delete")
    config = ET.Element(f"{{{NC}}}config")
    config.append(native)
    return ET.tostring(config, encoding="unicode")


def read_running(session, change):
    result = session.get_config(source="running", filter=("subtree", subtree(change)))
    root = ET.fromstring(result.data_xml)
    path = f"x:native/x:interface/x:{change.kind}[x:name='{change.number}']"
    entry = root.find(path, NS)
    if entry is None:
        if change.kind == "Loopback":
            return None
        raise LookupError("Missing physical port")
    if change.action == "description":
        return entry.findtext("x:description", namespaces=NS)
    if change.action == "ipv4":
        base = "x:ip/x:address/x:primary/x:"
        return " ".join(entry.findtext(base + leaf, "", NS) for leaf in ("address", "mask"))
    return "down" if entry.find("x:shutdown", NS) is not None else "up"


def handle(command, connect, port=DEMO_PORT):
    command = command.strip()
    if command == "!help":
        return help_text(port)
    try:
        change = parse(command, port)
    except ValueError:
        LOG.warning("Rejected invalid or unapproved command")
        return "Invalid command or unapproved target. Try !help."
    label = f"{change.target} {change.action}"
    LOG.info("Attempt %s", label)
    stage = "connection"
    try:
        with connect() as session:
            stage = "lock"
            with session.locked("running"):
                stage = "initial read"
                matched = read_running(session, change) == change.value
                if not matched:
                    stage = "configuration"
                    result = session.edit_config(target="running", config=subtree(change, True),
                                                 default_operation="merge")
                    if not result.ok:
                        raise RuntimeError
                    stage = "verification"
                    if read_running(session, change) != change.value:
                        LOG.error("Verification mismatch %s", label)
                        return f"Verification failed for {label}. Inspect running-config."
                stage = "session cleanup"
        status = "unchanged" if matched else "applied"
        LOG.info("Verified %s %s", status, label)
        return f"Success (verified, {status}): {label} = {change.value}"
    except Exception as exc:
        LOG.error("%s failed for %s (%s)", stage, label, type(exc).__name__)
        return f"NETCONF {stage} failed for {label}. Check running-config before retrying."


class Lab:
    """In-memory running datastore with keyed interface entries."""
    ok = True

    def __init__(self):
        self.data = ET.Element(f"{{{NC}}}data")
        self.interfaces = child(child(self.data, "native"), "interface")
        child(child(self.interfaces, "GigabitEthernet"), "name", "1/0/1")

    @property
    def data_xml(self):
        return ET.tostring(self.data, encoding="unicode")

    def locked(self, target):
        return nullcontext()

    def get_config(self, source, filter):
        return self

    def edit_config(self, target, config, default_operation):
        patch = ET.fromstring(config).find("x:native/x:interface", NS)[0]
        key = patch.findtext("x:name", namespaces=NS)
        entry = self.interfaces.find(f"{patch.tag}[x:name='{key}']", NS)
        if entry is None:
            self.interfaces.append(patch)
            return self
        for node in patch:
            if node.tag == f"{{{XE}}}name":
                continue
            old = entry.find(node.tag)
            if old is not None:
                entry.remove(old)
            if node.get(f"{{{NC}}}operation") != "delete":
                entry.append(node)
        return self


def connect_device():
    from ncclient import manager
    return manager.connect(host=os.environ["DEVICE_HOST"], port=830,
                           username=os.environ["DEVICE_USER"],
                           password=os.environ["DEVICE_PASSWORD"],
                           hostkey_verify=True, allow_agent=False,
                           look_for_keys=False, timeout=20)


def webex(path, body=None):
    request = urllib.request.Request(
        "https://webexapis.com/v1/" + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Bearer " + os.environ["WEBEX_TOKEN"],
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.load(response)


def process(message, room, users, me, connect, port=DEMO_PORT):
    sender = message.get("personId")
    if message.get("roomId") != room or sender == me["id"]:
        return
    if sender not in users:
        LOG.warning("Unauthorized sender denied")
        return
    command = message.get("text", "").strip()
    if message.get("roomType") == "group":
        if me["id"] not in message.get("mentionedPeople", []):
            return
        command = command.removeprefix("@" + me["displayName"]).removeprefix(
            me["displayName"]).strip()
    if command.startswith(("!", "/")):
        webex("messages", {"roomId": room, "text": handle(command, connect, port)})


def live():
    for key in ("WEBEX_TOKEN", "ROOM_ID", "SUPPORT_IDS", "DEVICE_HOST",
                "DEVICE_USER", "DEVICE_PASSWORD"):
        if not os.getenv(key, "").strip():
            raise SystemExit("Missing " + key)
    from ncclient import manager  # Fail early if live dependencies are missing.
    port = approved_port(os.getenv("LAB_PORT", ""), os.getenv("MGMT_PORT", ""))
    room = os.environ["ROOM_ID"]
    users = {s.strip() for s in os.environ["SUPPORT_IDS"].split(",")} - {""}
    me = webex("people/me")
    query = {"roomId": room, "max": 100}
    if webex("rooms/" + urllib.parse.quote(room, safe=""))["type"] == "group":
        query["mentionedPeople"] = "me"
    path = "messages?" + urllib.parse.urlencode(query)
    seen = {m["id"] for m in webex(path).get("items", [])}
    print("Ready for new commands.", flush=True)
    while True:
        time.sleep(5)
        try:
            messages = webex(path).get("items", [])
        except Exception as exc:
            print("Poll failed:", type(exc).__name__, flush=True)
            time.sleep(30)
            continue
        dispatch(messages, seen, room, users, me, connect_device, port)


def dispatch(messages, seen, room, users, me, connect, port=DEMO_PORT):
    for message in reversed(messages):
        if message["id"] in seen:
            continue
        seen.add(message["id"])
        try:
            process(message, room, users, me, connect, port)
        except Exception as exc:
            print("Reply failed. Check device before retry:", type(exc).__name__, flush=True)


if __name__ == "__main__":
    LOG.setLevel(logging.INFO)
    logging.basicConfig(filename="operations.log", level=logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        live()
    else:
        lab = Lab()
        print("OFFLINE SIMULATION. !quit exits. " + help_text(DEMO_PORT))
        while True:
            try:
                line = input("Engineer> ")
            except EOFError:
                break
            if line.strip() == "!quit":
                break
            print("Bot>", handle(line, lambda: nullcontext(lab)))
