# Phase 2 RAG evidence (ingestion and citations)

Generated: `2026-11-26T14:26:09.892176+00:00`

This report contains real PyMuPDF extraction and page-aware chunking output
for the committed sample PDFs. No embedding provider was involved.

## Summary

- Documents: 4
- Pages: 15
- Chunks: 34
- Citations verified: 34/34

## Documents

| Document | Pages | Text pages | Chunks | Empty pages | Image-only pages |
|---|---:|---:|---:|---|---|
| Computer_Networks_Chapter.pdf | 6 | 6 | 14 | none | none |
| Data_Structures_Chapter.pdf | 5 | 5 | 11 | none | none |
| Conflicting_Statements_Networking.pdf | 2 | 2 | 4 | none | none |
| Insufficient_Evidence_Computing.pdf | 2 | 2 | 5 | none | none |

## Example chunks and citations

### Computer_Networks_Chapter.pdf

- `[Source: Computer_Networks_Chapter.pdf, Page 1, Section: Computer Networks: A Concise Chapter]`
  - chunk: `evidence-d0bffebc38e4-p0001-c0000`
  - page: 1; section: Computer Networks: A Concise Chapter
  - text: Computer Networks: A Concise Chapter Original sample material for EduAgent RAG evaluation...
- `[Source: Computer_Networks_Chapter.pdf, Page 1, Section: 1.1 What Is a Computer Network?]`
  - chunk: `evidence-d0bffebc38e4-p0001-c0001`
  - page: 1; section: 1.1 What Is a Computer Network?
  - text: 1.1 What Is a Computer Network? A computer network is a set of interconnected devices that exchange data using shared communication protocols. Nodes can be computers, servers, switches, routers, or mobile devices. Links ...
- `[Source: Computer_Networks_Chapter.pdf, Page 1, Section: 1.2 The OSI Reference Model]`
  - chunk: `evidence-d0bffebc38e4-p0001-c0002`
  - page: 1; section: 1.2 The OSI Reference Model
  - text: 1.2 The OSI Reference Model The OSI reference model organizes network communication into seven layers: physical, data link, network, transport, session, presentation, and application. Each layer provides services to the ...

### Data_Structures_Chapter.pdf

- `[Source: Data_Structures_Chapter.pdf, Page 1, Section: Data Structures: Linear Structures and Trees]`
  - chunk: `evidence-fac04383b7a0-p0001-c0000`
  - page: 1; section: Data Structures: Linear Structures and Trees
  - text: Data Structures: Linear Structures and Trees Original sample material for EduAgent RAG evaluation...
- `[Source: Data_Structures_Chapter.pdf, Page 1, Section: 1.1 Arrays]`
  - chunk: `evidence-fac04383b7a0-p0001-c0001`
  - page: 1; section: 1.1 Arrays
  - text: 1.1 Arrays An array stores a fixed-size sequence of elements in contiguous memory. Because the address of each element can be computed from its index, reading or writing an element by index takes O(1) time. Inserting or ...
- `[Source: Data_Structures_Chapter.pdf, Page 1, Section: 1.2 Linked Lists]`
  - chunk: `evidence-fac04383b7a0-p0001-c0002`
  - page: 1; section: 1.2 Linked Lists
  - text: 1.2 Linked Lists A linked list stores elements in nodes. Each node contains a value and a reference to the next node. A singly linked list supports O(1) insertion at the head, while searching for a value takes O(n) time ...

### Conflicting_Statements_Networking.pdf

- `[Source: Conflicting_Statements_Networking.pdf, Page 1, Section: Conflicting Statements: Transport Protocols]`
  - chunk: `evidence-8af2c4cdceb5-p0001-c0000`
  - page: 1; section: Conflicting Statements: Transport Protocols
  - text: Conflicting Statements: Transport Protocols Deliberately contradictory sample for conflict-resolution testing...
- `[Source: Conflicting_Statements_Networking.pdf, Page 1, Section: 1.1 Statement Set A]`
  - chunk: `evidence-8af2c4cdceb5-p0001-c0001`
  - page: 1; section: 1.1 Statement Set A
  - text: 1.1 Statement Set A According to Statement Set A, TCP is a connectionless protocol that does not guarantee delivery. In this account, TCP sends independent datagrams without a handshake, and packets may be lost, duplicat...
- `[Source: Conflicting_Statements_Networking.pdf, Page 2, Section: 2.1 Statement Set B]`
  - chunk: `evidence-8af2c4cdceb5-p0002-c0002`
  - page: 2; section: 2.1 Statement Set B
  - text: 2.1 Statement Set B According to Statement Set B, TCP is connection-oriented and provides reliable, ordered delivery. It establishes a connection with a three-way handshake and uses sequence numbers, acknowledgements, an...

### Insufficient_Evidence_Computing.pdf

- `[Source: Insufficient_Evidence_Computing.pdf, Page 1, Section: Computing Fundamentals: A Short Overview]`
  - chunk: `evidence-2abe4fc53179-p0001-c0000`
  - page: 1; section: Computing Fundamentals: A Short Overview
  - text: Computing Fundamentals: A Short Overview Sample material that intentionally omits advanced topics...
- `[Source: Insufficient_Evidence_Computing.pdf, Page 1, Section: 1.1 What Is a Computer?]`
  - chunk: `evidence-2abe4fc53179-p0001-c0001`
  - page: 1; section: 1.1 What Is a Computer?
  - text: 1.1 What Is a Computer? A computer is an electronic device that accepts data as input, processes it according to stored instructions, and produces output. The central processing unit (CPU) executes instructions. Main mem...
- `[Source: Insufficient_Evidence_Computing.pdf, Page 1, Section: 1.2 Hardware and Software]`
  - chunk: `evidence-2abe4fc53179-p0001-c0002`
  - page: 1; section: 1.2 Hardware and Software
  - text: 1.2 Hardware and Software Hardware refers to the physical components of a computer, such as the processor, memory, disk, keyboard, and display. Software refers to the instructions and data that tell the hardware what to ...

