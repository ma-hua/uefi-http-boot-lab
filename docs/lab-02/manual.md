# LAB-02 · UEFI BootOrder and fallback after a boot failure

This lab tests how UEFI firmware follows `BootOrder` and what happens when the first boot option fails. Both clients use the same default order in [lab.yaml](../../labs/LAB-02/lab.yaml). On C1, change which option comes first and check which EFI program runs. On C2, keep the default order and verify that the firmware automatically tries the next option when the first program returns an error.

<a id="architecture"></a>
## 01 Lab architecture

![C1 boots three times with a different first option each time. C2 falls back from a fixed HTTP URL to a DHCP-provided HTTP URL during a single boot.](../assets/diagrams/lab-02-boot-order.svg)

<a id="start"></a>
## 02 Prepare the lab

Follow the [Quick Start](../quickstart/QuickStart.md) to set up the firmware and configure `hostUser`. In Ubuntu, run the following commands from the repository root.

```sh
bash labs/LAB-02/lab.sh plan --commands
bash labs/LAB-02/lab.sh build
bash labs/LAB-02/lab.sh check
```

`plan` previews the boot plan and configuration. `build` generates the lab files. `check` verifies that the generated files match the configuration.

Start the server.

```sh
sudo bash labs/LAB-02/lab.sh server
```

When you see `READY`, leave the server running and open a second terminal to start the clients. After each boot, check the serial output, then press Ctrl+A, release both keys, and press x to exit the client before starting the next run.

<a id="results"></a>
## 03 C1 · Change the boot order

In [lab.yaml](../../labs/LAB-02/lab.yaml), `bootOrder` sets C1’s default boot order. `httpBoot.url` specifies the URI stored in the firmware. Both clients use the same DHCP rules. The server selects `http.efi` for `HTTPClient` requests and `pxe.efi` for `PXEClient` requests.

```yaml
network:
  dhcp:
    noOverride: true
    matches:
      web: {vendorClass: HTTPClient, forceOptions: {60: HTTPClient}}
      pxe: {vendorClass: PXEClient}
    bootRules:
      - {tags: [web], file: http://192.0.2.1/http.efi}
      - {tags: [pxe], file: pxe.efi, serverAddress: 192.0.2.1}

machines:
  C1:
    bootOrder: [http-uri, http-dhcp, pxe]
    httpBoot:
      url: http://192.0.2.1/uri.efi
      ipv4:
        mode: dhcp
```

Boot C1 three times, running one command at a time. For each run, `--boot` moves the selected option to the front of the boot order. The remaining options keep their relative order, and the DHCP configuration stays the same.

```sh
sudo bash labs/LAB-02/lab.sh C1 --boot http-uri
sudo bash labs/LAB-02/lab.sh C1 --boot http-dhcp
sudo bash labs/LAB-02/lab.sh C1 --boot pxe
```

| Command option | First boot entry | File loaded | Expected serial output |
|---|---|---|---|
| `--boot http-uri` | `Boot0100` · Firmware URI | [uri.efi](../../labs/LAB-02/src/uri.c) | URI / EFI RUNNING |
| `--boot http-dhcp` | `Boot0101` · DHCP HTTP | [http.efi](../../labs/LAB-02/src/http.c) | HTTP / EFI RUNNING |
| `--boot pxe` | `Boot0102` · PXE | [pxe.efi](../../labs/LAB-02/src/pxe.c) | PXE / EFI RUNNING |

<a id="fallback"></a>
## 04 C2 · Verify fallback when the first boot option fails

```sh
sudo bash labs/LAB-02/lab.sh C2
```

Keep the default order `http-uri → http-dhcp → pxe`. Watch for both messages in sequence during a single boot.

1. The firmware successfully downloads [uri-failed.efi](../../labs/LAB-02/src/uri-failed.c). The program prints `URI / EFI FAILED / EFI_UNSUPPORTED` and returns `EFI_UNSUPPORTED` to the firmware.
2. The firmware automatically tries the next boot option and loads [http.efi](../../labs/LAB-02/src/http.c). The program prints `HTTP / EFI RUNNING` and continues running.
