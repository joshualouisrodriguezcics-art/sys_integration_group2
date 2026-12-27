import unittest
from unittest.mock import Mock, patch
from contextlib import nullcontext
import bot

DESC = '!change1 GigabitEthernet1/0/1 "Uplink to Core"'
IP = '!change2 Loopback10 10.10.10.1 255.255.255.255'
DOWN = '!change3 GigabitEthernet1/0/1 down'
UP = DOWN.replace("down", "up")


class Provisioning(unittest.TestCase):
    def setUp(self):
        self.lab = bot.Lab()
        self.connect = Mock(return_value=nullcontext(self.lab))
        self.lab.edit_config = Mock(wraps=self.lab.edit_config)

    def test_slide_six(self):
        for command in (DESC, IP, DOWN, UP):
            self.assertIn("verified, applied", bot.handle(command, self.connect))
        self.assertEqual(self.lab.edit_config.call_count, 4)
        for command in (DESC, IP, UP):
            self.assertIn("unchanged", bot.handle(command, self.connect))
        self.assertEqual(self.lab.edit_config.call_count, 4)

    def test_replace_loopback_ip(self):
        bot.handle(IP, self.connect)
        self.assertIn("verified, applied", bot.handle(IP.replace(".1 ", ".2 "), self.connect))
        self.assertNotIn("10.10.10.1", self.lab.data_xml)

    def test_wrong_mask(self):
        bot.handle(IP, self.connect)
        self.lab.edit_config = Mock(ok=True)
        self.assertIn("Verification failed", bot.handle(IP[:-3]+"0", self.connect))

    def test_unapplied_edit(self):
        self.lab.edit_config = Mock()
        self.assertIn("Verification failed", bot.handle(DOWN, self.connect))

    def test_bad_arguments(self):
        for cmd in (IP.replace("10.10", "333.3"), IP.replace("255.255", "255.0"),
                    IP.replace("Loopback10", "Loopback0"), IP.replace(".1 ", ".0 ")[:-3]+"0",
                    DESC.replace('"', ''), DOWN.replace('down', 'delete'), '/hostname LAB',
                    DOWN.replace("1/0/1", "1"), DESC+"\n"+DOWN, "!change4"):
            self.assertIn("Invalid", bot.handle(cmd, self.connect), cmd)
        self.connect.assert_not_called()

    def test_management(self):
        with self.assertRaises(ValueError):
            bot.approved_port("GigabitEthernet1", "GigabitEthernet1")
        port = bot.approved_port("GigabitEthernet2", "GigabitEthernet1")
        self.assertIn("Invalid", bot.handle(DOWN, self.connect, port))
        self.connect.assert_not_called()
        self.assertEqual(bot.parse("!change3 GigabitEthernet2 up", port).number, "2")

    def test_no_port(self):
        self.lab.interfaces.clear()
        self.assertIn("initial read failed", bot.handle(UP, self.connect))
        self.lab.edit_config.assert_not_called()

    def test_rejected_edit(self):
        self.lab.edit_config.return_value = Mock(ok=False)
        self.assertIn("configuration failed", bot.handle(DESC, self.connect))

    def test_disconnect(self):
        self.connect.side_effect = TimeoutError("private details")
        reply = bot.handle(IP, self.connect)
        self.assertIn("connection failed", reply)
        self.assertNotIn("private details", reply)

    @patch("bot.webex")
    def test_room_and_duplicates(self, api):
        me = dict(id="bot", displayName="Support Bot")
        msg = dict(id="1", roomId="lab", roomType="group", personId="tech",
                   mentionedPeople=["bot"], text="Support Bot " + DOWN)
        seen = set()
        for override in [dict(id="2", personId="guest"), dict(id="3", roomId="other"),
                         dict(id="4", mentionedPeople=[]), dict(id="5", personId="bot"), {}, {}]:
            bot.dispatch([msg | override], seen, "lab", {"tech"}, me, self.connect)
        api.assert_called_once_with("messages", dict(roomId="lab",
                                    text="Success (verified, applied): GigabitEthernet1/0/1 state = down"))
        self.connect.assert_called_once()

    @patch("bot.webex")
    def test_failure_reply(self, api):
        self.connect.side_effect = TimeoutError()
        bot.process(dict(roomId="lab", personId="tech", text=DESC),
                    "lab", {"tech"}, {"id":"bot"}, self.connect)
        self.assertEqual(api.call_args.args[1]["roomId"], "lab")
        self.assertIn("connection failed", api.call_args.args[1]["text"])

    def test_log(self):
        with self.assertLogs("provisioning", level="INFO") as logs:
            bot.handle(DESC, self.connect)
        self.assertIn("Attempt", logs.output[0])
        self.assertIn("Verified applied", logs.output[1])
