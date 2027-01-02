# DHCP Server Design

```mermaid
flowchart TB
    A["labs/defaults.yaml<br/>Network defaults"] --> C["Python build process"]
    B["lab.yaml<br/>Match criteria and boot rules"] --> C
    C --> D["build/dhcp.conf"]
    D -->|"Copy to the session directory at startup"| E["dnsmasq"]
    E --> F["DHCPv4 server<br/>Address allocation and boot parameters"]
    E --> G["TFTP server<br/>Boot file transfer"]
    C -->|"Build and publish boot files"| J["build/www<br/>HTTP document root and TFTP root"]
    G -->|"Read files"| J
    H["Python HTTP server"] -->|"Read files"| J
```

The framework uses Python to translate YAML declarations into a dnsmasq configuration. At runtime, **dnsmasq selects a boot file for each DHCP request. The client then downloads the file over TFTP or HTTP.**

## 1. Configure three network boot paths

In this example, the server at `192.0.2.1` supports three boot paths. UEFI HTTP Boot clients download an EFI application directly. Clients already running iPXE retrieve a script. x64 UEFI clients starting through PXE first load iPXE.

The following `network` section in `lab.yaml` inherits the address pool and lease duration from the [shared defaults](../../labs/defaults.yaml). The example assumes that `publish` makes all three files available.

```yaml
network:
  dhcp:
    noOverride: true
    matches:
      web:  {vendorClass: HTTPClient, forceOptions: {60: HTTPClient}}
      pxe:  {vendorClass: PXEClient}
      ipxe: {userClass: iPXE}
      x64:  {clientArch: 7}
    bootRules:
      - {tags: [web], file: http://192.0.2.1/http.efi}
      - {tags: [ipxe], file: http://192.0.2.1/entry.ipxe}
      - {tags: [pxe, x64, "!ipxe"], file: snponly.efi, serverAddress: 192.0.2.1}
```

### `noOverride` · Preserve the BOOTP header fields

DHCPv4 retains the BOOTP server name (`sname`) and boot file name (`file`) fields. dnsmasq can move their contents into DHCP options and reuse the fields for additional options. Setting `noOverride: true` enables `dhcp-no-override` to prevent this reuse.

### `matches` · Classify incoming requests

DHCP messages carry additional information in numbered **options**. dnsmasq checks each request against the configured criteria. A single request can receive multiple tags.

| User-defined tag | Match criterion | What dnsmasq checks |
|---|---|---|
| `web` | `vendorClass: HTTPClient` | Option 60 (Vendor Class Identifier) contains `HTTPClient` |
| `pxe` | `vendorClass: PXEClient` | Option 60 contains `PXEClient` |
| `ipxe` | `userClass: iPXE` | Option 77 (User Class) contains `iPXE` |
| `x64` | `clientArch: 7` | Option 93 (Client System Architecture Type) lists `7` for x64 UEFI |

In `x64: {clientArch: 7}`, `x64` is a tag local to dnsmasq, `clientArch` selects the option to inspect, and `7` is a [registered architecture type](https://www.iana.org/assignments/dhcpv6-parameters/#processor-architecture). The same x64 device may report `16` when using UEFI HTTP Boot. The CPU model alone cannot tell you which rule will match.

Define one match criterion per tag. To match a network interface by MAC address, use `desk: {mac: "52:54:00:42:00:01"}`. Combine tags in `bootRules`.

### `forceOptions` · Specify DHCP reply options

`HTTPClient` appears twice because dnsmasq reads Option 60 from the request and writes Option 60 to the reply.

| Declaration | Direction | Effect |
|---|---|---|
| `vendorClass: HTTPClient` | Client → Server | Set the `web` tag if Option 60 contains `HTTPClient`. |
| `forceOptions: {60: HTTPClient}` | Server → Client | For requests tagged `web`, include Option 60 with the value `HTTPClient` in the reply. |

Each key in `forceOptions` is an option code. Its value specifies what dnsmasq sends, even if the client did not request that option. These settings affect only the reply.

### `bootRules` · Select a boot file

| Field | What to specify | Example |
|---|---|---|
| `tags` | Conditions that must all hold | `[pxe, x64, "!ipxe"]` requires both `pxe` and `x64` and excludes `ipxe`. |
| `file` | A complete URI or a boot file name | `http://192.0.2.1/entry.ipxe` gives the full download location. `snponly.efi` gives only the file name. |
| `serverAddress` | Optional IPv4 address of the boot server | Paired with `snponly.efi`, `192.0.2.1` tells the PXE client which TFTP server to contact. |

The `!` prefix requires a tag to be absent. Quote `"!ipxe"` so YAML treats it as a string. A client can still obtain an IP address when no boot rule matches.

## 2. Why one device receives two different boot files

The third rule directs the UEFI firmware to download `snponly.efi`, an iPXE executable for x64 UEFI. Once the firmware starts iPXE, iPXE initiates its own DHCP exchange.

The diagram summarizes each DHCP exchange by showing the relevant client options and the boot parameters returned by the server.

```mermaid
sequenceDiagram
    participant C as Boot client
    participant D as DHCPv4 server (dnsmasq)
    participant T as TFTP server (dnsmasq)
    participant H as HTTP server
    Note over C,D: Stage 1 · UEFI PXE boot
    C->>D: Vendor Class Identifier: PXEClient…<br/>Architecture type: 7 · No iPXE User Class
    D-->>C: Boot file name: snponly.efi<br/>Next server: 192.0.2.1
    C->>T: TFTP Read Request (RRQ) for snponly.efi
    T-->>C: TFTP data transfer (iPXE EFI application)
    Note over C,D: Stage 2 · DHCP exchange initiated by iPXE
    C->>D: Vendor Class Identifier: PXEClient…<br/>Architecture type: 7 · User Class: iPXE
    D-->>C: Boot file URI: http://192.0.2.1/entry.ipxe
    C->>H: GET /entry.ipxe
    H-->>C: HTTP 200 OK (iPXE script)
```

| DHCP client | Tags in this example | `[ipxe]` | `[pxe, x64, "!ipxe"]` |
|---|---|---|---|
| UEFI firmware | `pxe`, `x64` | No match | Match |
| iPXE | `pxe`, `x64`, `ipxe` | Match | No match |

**Why exclude `ipxe`?** dnsmasq still assigns the `pxe` and `x64` tags to the second request. Without `"!ipxe"`, both rules could match and the client could load iPXE again.

This distinction relies on the [default iPXE User Class](https://ipxe.org/cfg/user-class). A custom iPXE build can change that value. All `!ipxe` tells you is that the request did not match the `ipxe` tag. Client-supplied class identifiers cannot authenticate a device.

## 3. How the framework applies the declarations

### Generated dnsmasq configuration

At build time, the framework writes the following directives to `build/dhcp.conf` in the order shown. The `set:` prefix assigns a tag. The `tag:` prefix tests for one.

```ini
dhcp-no-override
dhcp-vendorclass=set:web,HTTPClient
dhcp-option-force=tag:web,60,HTTPClient
dhcp-vendorclass=set:pxe,PXEClient
dhcp-userclass=set:ipxe,iPXE
dhcp-match=set:x64,option:client-arch,7
dhcp-boot=tag:web,http://192.0.2.1/http.efi
dhcp-boot=tag:ipxe,http://192.0.2.1/entry.ipxe
dhcp-boot=tag:pxe,tag:x64,tag:!ipxe,snponly.efi,,192.0.2.1
```

In the last line, the two consecutive commas leave the server name empty. The IPv4 address that follows comes from `serverAddress`. See the [dnsmasq manual](https://thekelleys.org.uk/dnsmasq/docs/dnsmasq-man.html) for the full directive syntax.
