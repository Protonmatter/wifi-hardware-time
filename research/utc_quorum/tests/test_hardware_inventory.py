"""Only the three documented INF layouts are in scope."""

import unittest
from unittest.mock import patch

from verification import hardware_inventory as inv

INF = r"""
[Version]
DriverVer = 07/22/2024,3.22.3.0
[Manufacturer]
%v% = USB, NTamd64, NTarm64.10.0...22000
[USB.NTamd64]
%d%=Wrong,USB\VID_0B95&PID_1790&REV_0200
[USB.NTarm64.10.0...22000]
%d% = nic,USB\VID_0B95&PID_1790&REV_0200 ; comment
[nic.NT]
DelReg = remove
[nic.NT.Services]
AddService = AX,2,s
[s]
ServiceBinary = %13%\AxUsbEth.sys
[remove]
HKR,Ndi\params\*PtpHardwareTimestamp
[other]
HKR,Ndi\params\*PtpHardwareTimestamp,Default,0,"0"
"""
PROFILE = inv.PROFILES["axusbeth"]


class Packages(unittest.TestCase):
    def test_delete_only_and_unreferenced_default(self):
        r = inv.declaration(INF, PROFILE)
        self.assertEqual(r["ptp"], "remove-only")
        self.assertEqual(r["slot"], "hardware")
        self.assertEqual(r["driver_ver"], "3.22.3.0")
        self.assertEqual(
            inv.declaration(INF.replace("DelReg = remove", ""), PROFILE)["ptp"],
            "unseen",
        )

    def test_compatible_id_disabled_default(self):
        text = INF.replace("nic,USB", "nic,, USB").replace(
            "DelReg = remove", "AddReg = other"
        )
        r = inv.declaration(text, PROFILE)
        self.assertEqual((r["slot"], r["ptp"]), ("compatible", "default-off"))

    def test_conflicting_registry_and_unrecognized_layouts(self):
        for old, new in (
            ("DelReg = remove", "DelReg = remove\nAddReg = other"),
            ("NTarm64", "NTx86"),
            ("nic,USB", "nic,moreUSB"),
            ("[nic.NT]", "[nic.NT]\n[niC.NT]"),
            ("[nic.NT]", "[nic.NT]\nNeeds=Unknown"),
            ("[nic.NT]", "[nic.NT]\nAddReg=missing"),
            ("[nic.NT]", "[nic.NT]\n[nic]"),
            ("%13%", "%13%\\.."),
            ("AxUsbEth.sys", "wrong.sys"),
            ("AddService = AX,2,s", "AddService = AX,2,s\nAddService=AX,2,s"),
        ):
            with self.subTest(old=old, new=new), self.assertRaises(ValueError):
                inv.declaration(INF.replace(old, new), PROFILE)

    def test_unsupported_flag_and_indirect_setting(self):
        text = INF.replace("DelReg = remove", "AddReg = other")
        for flag in ("0x00000004", "0x00000010", "BOGUS", "%REG_SZ%"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                inv.declaration(text.replace(",0,", f",{flag},"), PROFILE)
        for addition in (
            '\nHKR,Ndi\\params\\%ts%,Default,0,"1"\n[Strings]\nts="*PtpHardwareTimestamp"',
            "\nHKR,Ndi\\params\\*PtpHardware\\\nTimestamp,Default,0,1",
        ):
            with self.assertRaises(ValueError):
                inv.declaration(text + addition, PROFILE)
        for bad in (
            INF.replace("AX,2,s", ",2,s"),
            INF.replace("NTarm64.10.0...22000", "NTarm64.."),
        ):
            with self.assertRaises(ValueError):
                inv.declaration(bad, PROFILE)

    def test_image_and_signature_no_positive_from_missing_evidence(self):
        image = bytearray(256)
        image[:2] = b"MZ"
        image[60] = 128
        image[128:134] = b"PE\0\0\x64\xaa"
        self.assertTrue(inv.native(bytes(image), "Valid", "Catalog"))
        for status, kind in (
            ("NotSigned", "None"),
            ("UnknownError", "Catalog"),
            ("Valid", "None"),
        ):
            self.assertFalse(inv.native(bytes(image), status, kind))
        image[133] = 0x86
        self.assertFalse(inv.native(bytes(image), "Valid", "Catalog"))
        for bad in (bytes(image[:129]), b"", bytes(256)):
            self.assertFalse(inv.native(bad, "Valid", "Catalog"))

    def test_missing_ambiguous_and_unverified_packages_stay_held(self):
        self.assertEqual(inv.scan([], None)["packages"]["axusbeth"]["state"], "absent")
        item = {"name": "axusbeth"}
        self.assertEqual(
            inv.scan([item, item], None)["packages"]["axusbeth"]["state"], "ambiguous"
        )
        with patch.object(inv, "inspect", side_effect=ValueError("private path")):
            report = inv.scan([item], None)
            self.assertEqual(report["packages"]["axusbeth"]["state"], "unverified")
            self.assertNotIn("private path", str(report))
            self.assertIsNone(report["timestamp_capabilities"])
            self.assertFalse(report["physically_verified"])
