# Engineering Guidelines

This project explores how network boot works in practice. **Automate the operational work of running experiments. Keep the technical variables visible.**

When designing, implementing, or reviewing code, answer the following questions and use your answers to guide the implementation.

## 1. What problem am I actually solving?

Identify the outcome the user needs, how the system behaves today, and the actual technical constraints. Before deciding the scope of a change, clarify what the experimenter wants to investigate and how they will observe the results. Do not expand the scope without authorization or redefine the problem to make implementation easier.

## 2. Who should own this logic?

Shared components provide capabilities. Callers choose policy. Infra implements capabilities as needed. Each Lab explicitly declares its experimental conditions and policies in YAML. Do not turn a choice made for one experiment into a default for shared infrastructure.

For example, a DHCP server assigns addresses and provides boot URIs according to its configuration. It has no need to know what LAB-01 is and should leave the choice of boot image for each machine to the experimenter. Infra must not infer from a VM name such as `C1` that the server should select boot files by MAC address.

## 3. Does the interface accurately represent the underlying components and their capabilities?

Each configuration setting should have a clear, independent meaning. Trace it from its declaration to the effective configuration and verify that changing it has the intended effect. Never accept a parameter and then ignore it in the implementation.

For example, NIC IPv4 Configuration and HTTP Boot IPv4 Configuration are separate firmware settings. Declare and apply them independently, even when their current values are identical.

## 4. Does this logic need to exist?

Every configuration field, abstraction, function, dependency, conditional branch, and automatic inference must serve a current need or satisfy a technical constraint. Do not build for hypothetical requirements.

When reviewing existing logic, first ask what would happen if you removed it. If removal preserves required functionality and the meaning of the experiment while respecting technical constraints, delete it. Only then consider how to simplify what remains.

**Eliminate the problem before optimizing the code that solves it.** If the design itself creates the complexity, revisit that design before adding workarounds, compatibility layers, or special cases. Keep distinct responsibilities separate even when that means some repetition.

If the current experiment only needs MAC address matching, Infra can implement just that capability. The Lab explicitly declares the match conditions. Extend the declarations and implementation when an experiment needs another matching method.

## 5. Does automation hide the technical variables under investigation?

Infra can automate network creation, service configuration generation, VM startup, and evidence collection. Experimenters should be able to trace generated configuration back to the corresponding declarations and change server rules and client behavior independently.

Validation must distinguish configurations the framework cannot run from mismatches an experiment deliberately introduces. As long as the environment can run, let experimenters observe outcomes such as a request matching no rule, a server delivering the wrong boot file, or a client failing to boot.

When reviewing DHCP boot file selection, ask the following questions.

- Do the server declarations show which request fields the server uses to select a boot file? If a physical device replaces the VM, can we explain how the same rules apply using information from its actual requests?
- Can we change only the client's MAC address and leave the server rules unchanged? Can we explain the outcome using DHCP packets and service logs?
- When an experiment studies boot file selection by MAC address, Infra can translate explicit rules into dnsmasq configuration. When the experiment studies tags themselves, can the experimenter directly inspect and change how tags are set and combined?

## 6. Above all, make the project easy to understand and maintain

The primary goal of engineering work is to deliver something other engineers can use. Completing the immediate task is only part of that goal.

- Design interfaces, configuration, and code around established domain concepts and their technical meanings. Engineers familiar with the field should be able to understand the system's design and behavior without knowing its internal implementation.
- Avoid unnecessary project-specific concepts, implicit mappings, and special conventions that users have to learn.
- Abstractions should make the system easier to understand and maintain while keeping its actual technical behavior and complexity visible.
- Other engineers should be able to understand, use, verify, and modify the project independently, without relying on the original author or an AI to explain the design.

**Before making any design decision, ask yourself whether it helps other engineers understand and solve the problem or creates another problem they must first understand.**
