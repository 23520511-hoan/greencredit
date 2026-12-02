# Analysis results for None

## Jump to an arbitrary instruction
- SWC ID: 127
- Severity: High
- Contract: MAIN
- Function name: `fallback`
- PC address: 23
- Estimated Gas Usage: 48 - 2445

### Description

The caller can redirect execution to arbitrary bytecode locations.
It is possible to redirect the control flow to arbitrary locations in the code. This may allow an attacker to bypass security controls or manipulate the business logic of the smart contract. Avoid using low-level-operations and assembly to prevent this issue.

### Initial State:

Account: [ATTACKER], balance: 0x0, nonce:0, storage:{}
Account: [SOMEGUY], balance: 0x0, nonce:0, storage:{}

### Transaction Sequence

Caller: [CREATOR], function: unknown, txdata: 0x, decoded_data: , value: 0x0


