"""Generate original sample PDFs for EduAgent RAG testing.

Usage:
    .venv/bin/python scripts/generate_sample_pdfs.py

The PDFs are committed to ``sample_documents/`` so evidence runs are
reproducible. All content is original and written for this assignment.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_ROOT = PROJECT_ROOT / "sample_documents"

PAGE_WIDTH = 595
PAGE_HEIGHT = 842
LEFT = 60
RIGHT = 535
BODY_BOTTOM = 800


@dataclass(frozen=True)
class Block:
    kind: str  # title | subtitle | heading | body
    text: str


def _render_page(
    document: pymupdf.Document,
    blocks: list[Block],
    *,
    page_number: int,
    total_pages: int,
) -> None:
    page = document.new_page(width=PAGE_WIDTH, height=PAGE_HEIGHT)
    y = 58.0

    for block in blocks:
        if block.kind == "title":
            page.insert_text(
                (LEFT, y), block.text, fontsize=19, fontname="hebo", color=(0.05, 0.15, 0.35)
            )
            y += 32
        elif block.kind == "subtitle":
            page.insert_text(
                (LEFT, y), block.text, fontsize=10, fontname="helv", color=(0.35, 0.35, 0.35)
            )
            y += 28
        elif block.kind == "heading":
            remaining = page.insert_textbox(
                pymupdf.Rect(LEFT, y, RIGHT, y + 42),
                block.text,
                fontsize=13.5,
                fontname="hebo",
                color=(0.05, 0.15, 0.35),
                lineheight=1.2,
            )
            if remaining < 0:
                raise RuntimeError(f"Heading did not fit on page {page_number}: {block.text}")
            y += 27
        elif block.kind == "body":
            rect = pymupdf.Rect(LEFT, y, RIGHT, BODY_BOTTOM)
            remaining = page.insert_textbox(
                rect,
                block.text,
                fontsize=10.5,
                fontname="helv",
                lineheight=1.35,
                align=0,
            )
            if remaining < 0:
                raise RuntimeError(
                    f"Body text overflowed page {page_number}. Shorten the content: "
                    f"{block.text[:60]!r}"
                )
            y = BODY_BOTTOM - remaining + 10
        else:  # pragma: no cover - programming error
            raise ValueError(f"Unknown block kind: {block.kind}")

    page.insert_text(
        (LEFT, 820),
        f"Page {page_number} of {total_pages}",
        fontsize=8,
        fontname="helv",
        color=(0.45, 0.45, 0.45),
    )
    page.draw_line(
        pymupdf.Point(LEFT, 806), pymupdf.Point(RIGHT, 806), color=(0.8, 0.8, 0.8), width=0.5
    )


def build_pdf(path: Path, pages: list[list[Block]], *, title: str, subject: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    document = pymupdf.open()
    for index, blocks in enumerate(pages, start=1):
        _render_page(document, blocks, page_number=index, total_pages=len(pages))
    document.set_metadata(
        {
            "title": title,
            "author": "EduAgent Sample Content",
            "subject": subject,
            "keywords": "EduAgent, RAG, sample, educational",
            "creator": "EduAgent scripts/generate_sample_pdfs.py",
            "producer": "PyMuPDF",
        }
    )
    document.save(path, garbage=4, deflate=True)
    document.close()
    print(f"wrote {path.relative_to(PROJECT_ROOT)} ({len(pages)} pages)")


def networks_pdf() -> None:
    pages = [
        [
            Block("title", "Computer Networks: A Concise Chapter"),
            Block("subtitle", "Original sample material for EduAgent RAG evaluation"),
            Block("heading", "1.1 What Is a Computer Network?"),
            Block(
                "body",
                "A computer network is a set of interconnected devices that exchange data using "
                "shared communication protocols. Nodes can be computers, servers, switches, "
                "routers, or mobile devices. Links may be wired or wireless.",
            ),
            Block(
                "body",
                "Networks are commonly classified by scale. A local area network (LAN) covers a "
                "building or campus. A metropolitan area network (MAN) covers a city. A wide area "
                "network (WAN) spans countries. The Internet is the largest public WAN.",
            ),
            Block("heading", "1.2 The OSI Reference Model"),
            Block(
                "body",
                "The OSI reference model organizes network communication into seven layers: "
                "physical, data link, network, transport, session, presentation, and application. "
                "Each layer provides services to the layer above it and uses services from the "
                "layer below it.",
            ),
            Block(
                "body",
                "The physical layer transmits bits over a medium. The data link layer frames bits "
                "and handles local delivery. The network layer routes packets between networks. "
                "The transport layer provides end-to-end delivery between processes.",
            ),
        ],
        [
            Block("heading", "1.3 The TCP/IP Model"),
            Block(
                "body",
                "The TCP/IP model has four layers: network access, internet, transport, and "
                "application. It is the practical model used by the Internet. The internet layer "
                "uses the Internet Protocol (IP) to route packets between networks.",
            ),
            Block("heading", "1.4 IP Addressing and Subnetting"),
            Block(
                "body",
                "An IPv4 address is 32 bits long and is written as four decimal octets, such as "
                "192.168.1.10. An IPv6 address is 128 bits long and is written in hexadecimal "
                "groups separated by colons.",
            ),
            Block(
                "body",
                "A subnet mask separates the network portion of an address from the host portion. "
                "In the prefix 192.168.1.0/24, the first 24 bits identify the network and the "
                "remaining 8 bits identify hosts. This prefix provides 254 usable host addresses "
                "because the all-zero and all-one host values are reserved.",
            ),
            Block(
                "body",
                "Private IPv4 ranges are 10.0.0.0/8, 172.16.0.0/12, and 192.168.0.0/16. These "
                "addresses are not routed on the public Internet without network address "
                "translation (NAT).",
            ),
        ],
        [
            Block("heading", "2.1 Routing Fundamentals"),
            Block(
                "body",
                "Routing is the process of selecting a path for a packet across one or more "
                "networks. A router maintains a routing table and forwards each packet toward the "
                "destination network. Routing protocols exchange reachability information so that "
                "tables can be built automatically.",
            ),
            Block("heading", "2.2 Distance Vector Routing"),
            Block(
                "body",
                "Distance vector routing shares a vector of distances to known destinations with "
                "directly connected neighbors. The Routing Information Protocol (RIP) is a classic "
                "distance vector protocol. RIP measures distance in hop count and treats a hop "
                "count of 16 as infinity, so a RIP route can use at most 15 hops.",
            ),
            Block("heading", "2.3 Link State Routing"),
            Block(
                "body",
                "Link state routing floods information about each router's local links to every "
                "router in an area. Each router then builds a complete topology map. Open Shortest "
                "Path First (OSPF) is a link state protocol, and it uses Dijkstra's shortest path "
                "first algorithm to compute the least-cost route to each destination.",
            ),
            Block(
                "body",
                "Border Gateway Protocol (BGP) is a path-vector protocol used between autonomous "
                "systems on the Internet. BGP selects routes using path attributes and policy "
                "rather than a simple hop count.",
            ),
        ],
        [
            Block("heading", "2.4 Transport Layer: TCP and UDP"),
            Block(
                "body",
                "The transport layer provides end-to-end communication between processes. Port "
                "numbers identify the sending and receiving application endpoints.",
            ),
            Block(
                "body",
                "The Transmission Control Protocol (TCP) is connection-oriented and reliable. It "
                "establishes a connection with a three-way handshake: the client sends SYN, the "
                "server replies SYN-ACK, and the client sends ACK. TCP uses sequence numbers, "
                "acknowledgements, and retransmission to provide reliable, ordered delivery.",
            ),
            Block(
                "body",
                "The User Datagram Protocol (UDP) is connectionless and does not guarantee "
                "delivery, ordering, or duplicate suppression. UDP has lower overhead and is used "
                "by applications such as DNS queries, streaming, and online games where timeliness "
                "may matter more than perfect reliability.",
            ),
        ],
        [
            Block("heading", "3.1 Application Layer Protocols"),
            Block(
                "body",
                "Application layer protocols define how user applications exchange data. Common "
                "examples include DNS for name resolution, HTTP for web content, SMTP for email "
                "submission, and SSH for secure remote login.",
            ),
            Block("heading", "3.2 Domain Name System (DNS)"),
            Block(
                "body",
                "The Domain Name System translates human-readable domain names such as "
                "www.example.com into IP addresses. DNS primarily uses UDP port 53 for queries; "
                "TCP port 53 is used for large responses and zone transfers. DNS servers are "
                "organized in a hierarchy of root, top-level domain, and authoritative servers.",
            ),
            Block("heading", "3.3 Hypertext Transfer Protocol (HTTP)"),
            Block(
                "body",
                "HTTP is a request-response protocol for transferring web resources. HTTP uses TCP "
                "port 80 by default. HTTPS is HTTP carried over TLS and uses TCP port 443 by "
                "default. TLS provides confidentiality and integrity between the client and server.",
            ),
        ],
        [
            Block("heading", "4.1 Network Security Basics"),
            Block(
                "body",
                "A firewall filters traffic according to rules about addresses, ports, and "
                "protocols. An intrusion detection system (IDS) monitors traffic for suspicious "
                "patterns and raises alerts. Encryption protects data confidentiality, while "
                "authentication verifies the identity of communicating parties.",
            ),
            Block("heading", "4.2 Chapter Summary"),
            Block(
                "body",
                "Key ideas: networks connect devices through layered protocols; IP provides "
                "addressing and routing; TCP provides reliable transport while UDP provides "
                "lightweight datagrams; DNS resolves names and HTTP transfers web resources; "
                "routing protocols such as RIP, OSPF, and BGP build forwarding tables.",
            ),
            Block(
                "body",
                "Key terms: LAN, WAN, OSI, TCP/IP, IPv4, IPv6, subnet mask, router, RIP, OSPF, "
                "BGP, TCP, UDP, DNS, HTTP, HTTPS, TLS, firewall, intrusion detection system.",
            ),
        ],
    ]
    build_pdf(
        SAMPLE_ROOT / "networks" / "Computer_Networks_Chapter.pdf",
        pages,
        title="Computer Networks: A Concise Chapter",
        subject="Computer Networks",
    )


def data_structures_pdf() -> None:
    pages = [
        [
            Block("title", "Data Structures: Linear Structures and Trees"),
            Block("subtitle", "Original sample material for EduAgent RAG evaluation"),
            Block("heading", "1.1 Arrays"),
            Block(
                "body",
                "An array stores a fixed-size sequence of elements in contiguous memory. Because "
                "the address of each element can be computed from its index, reading or writing an "
                "element by index takes O(1) time. Inserting or deleting an element in the middle "
                "of an array takes O(n) time because later elements must be shifted.",
            ),
            Block("heading", "1.2 Linked Lists"),
            Block(
                "body",
                "A linked list stores elements in nodes. Each node contains a value and a reference "
                "to the next node. A singly linked list supports O(1) insertion at the head, while "
                "searching for a value takes O(n) time because nodes are visited sequentially.",
            ),
            Block(
                "body",
                "A doubly linked list also stores a reference to the previous node, which allows "
                "backward traversal and O(1) removal when a reference to the node is already known. "
                "The trade-off is extra memory for the backward pointers.",
            ),
        ],
        [
            Block("heading", "1.3 Stacks"),
            Block(
                "body",
                "A stack is a last-in, first-out (LIFO) collection. The push operation adds an "
                "element to the top, and the pop operation removes the most recently added element. "
                "Stacks are used for function call management, expression evaluation, undo "
                "operations, and depth-first search.",
            ),
            Block("heading", "1.4 Queues"),
            Block(
                "body",
                "A queue is a first-in, first-out (FIFO) collection. Enqueue adds an element at the "
                "rear, and dequeue removes an element from the front. Queues are used for "
                "breadth-first search, printer scheduling, and producer-consumer buffering.",
            ),
            Block(
                "body",
                "A circular queue reuses array positions by wrapping the rear index back to the "
                "start. This avoids wasting space after many dequeues. A deque is a double-ended "
                "queue that supports insertion and removal at both ends.",
            ),
        ],
        [
            Block("heading", "2.1 Trees"),
            Block(
                "body",
                "A tree is a hierarchical data structure made of nodes connected by edges. The "
                "topmost node is the root. A node with no children is a leaf. The depth of a node "
                "is the number of edges from the root to that node, and the height of a tree is the "
                "maximum depth among its nodes.",
            ),
            Block("heading", "2.2 Binary Search Trees"),
            Block(
                "body",
                "A binary tree is a tree in which each node has at most two children, called the "
                "left child and the right child. A binary search tree (BST) adds an ordering rule: "
                "for every node, all values in the left subtree are smaller than the node value, "
                "and all values in the right subtree are larger.",
            ),
            Block(
                "body",
                "Searching in a balanced binary search tree takes O(log n) time because each "
                "comparison discards roughly half of the remaining nodes. In the worst case, an "
                "unbalanced BST degenerates into a linked list and search takes O(n) time.",
            ),
        ],
        [
            Block("heading", "2.3 Tree Traversals"),
            Block(
                "body",
                "Depth-first traversal visits a tree by following one branch as far as possible "
                "before backtracking. Inorder traversal visits the left subtree, then the node, "
                "then the right subtree; for a BST it produces values in sorted order. Preorder "
                "visits the node before its subtrees, and postorder visits the node after both "
                "subtrees.",
            ),
            Block(
                "body",
                "Breadth-first traversal, also called level-order traversal, visits all nodes at "
                "one depth before moving to the next depth. It is usually implemented with a queue.",
            ),
            Block("heading", "2.4 Complexity Summary"),
            Block(
                "body",
                "Array index access is O(1); array insertion or deletion is O(n). Linked list "
                "search is O(n); insertion at a known position is O(1). Stack push and pop are "
                "O(1). Queue enqueue and dequeue are O(1). Balanced BST search, insertion, and "
                "deletion are O(log n); an unbalanced BST can degrade to O(n).",
            ),
        ],
        [
            Block("heading", "3.1 Hash Tables"),
            Block(
                "body",
                "A hash table maps keys to values using a hash function. With a good hash function "
                "and a low load factor, average-case lookup, insertion, and deletion take O(1) "
                "time. Collisions occur when two keys map to the same bucket. Chaining stores "
                "colliding entries in a linked structure, while open addressing probes for another "
                "empty slot.",
            ),
            Block("heading", "3.2 Chapter Summary"),
            Block(
                "body",
                "Linear structures include arrays, linked lists, stacks, and queues. Trees add "
                "hierarchy, and binary search trees add ordering. Choosing a data structure requires "
                "balancing access time, update time, memory overhead, and the ordering guarantees "
                "required by the application.",
            ),
            Block(
                "body",
                "Key terms: array, linked list, node, stack, LIFO, queue, FIFO, circular queue, "
                "tree, root, leaf, height, binary tree, binary search tree, inorder, preorder, "
                "postorder, breadth-first search, hash table, collision, chaining, open addressing.",
            ),
        ],
    ]
    build_pdf(
        SAMPLE_ROOT / "data_structures" / "Data_Structures_Chapter.pdf",
        pages,
        title="Data Structures: Linear Structures and Trees",
        subject="Data Structures",
    )


def conflicting_pdf() -> None:
    pages = [
        [
            Block("title", "Conflicting Statements: Transport Protocols"),
            Block("subtitle", "Deliberately contradictory sample for conflict-resolution testing"),
            Block("heading", "1.1 Statement Set A"),
            Block(
                "body",
                "According to Statement Set A, TCP is a connectionless protocol that does not "
                "guarantee delivery. In this account, TCP sends independent datagrams without a "
                "handshake, and packets may be lost, duplicated, or reordered.",
            ),
            Block(
                "body",
                "Statement Set A also claims that UDP is connection-oriented and reliable. It says "
                "that UDP performs a three-way handshake before sending data and retransmits lost "
                "segments automatically.",
            ),
            Block(
                "body",
                "This page is intentionally inconsistent with page 2. Do not assume that either "
                "statement is correct without checking the evidence.",
            ),
        ],
        [
            Block("heading", "2.1 Statement Set B"),
            Block(
                "body",
                "According to Statement Set B, TCP is connection-oriented and provides reliable, "
                "ordered delivery. It establishes a connection with a three-way handshake and uses "
                "sequence numbers, acknowledgements, and retransmission.",
            ),
            Block(
                "body",
                "Statement Set B also claims that UDP is connectionless and does not guarantee "
                "delivery, ordering, or duplicate suppression. UDP simply sends datagrams with "
                "lower overhead than TCP.",
            ),
            Block("heading", "2.2 Contradiction Note"),
            Block(
                "body",
                "Statement Set A and Statement Set B directly contradict each other about both TCP "
                "and UDP. A correct reviewer must retrieve both passages, record both sources, "
                "consult the specialist, and escalate the unresolved conflict rather than choosing "
                "one statement arbitrarily.",
            ),
        ],
    ]
    build_pdf(
        SAMPLE_ROOT / "conflicting" / "Conflicting_Statements_Networking.pdf",
        pages,
        title="Conflicting Statements: Transport Protocols",
        subject="Networking Conflict Test",
    )


def insufficient_pdf() -> None:
    pages = [
        [
            Block("title", "Computing Fundamentals: A Short Overview"),
            Block("subtitle", "Sample material that intentionally omits advanced topics"),
            Block("heading", "1.1 What Is a Computer?"),
            Block(
                "body",
                "A computer is an electronic device that accepts data as input, processes it "
                "according to stored instructions, and produces output. The central processing "
                "unit (CPU) executes instructions. Main memory stores programs and data while they "
                "are in use, and secondary storage keeps data when power is removed.",
            ),
            Block("heading", "1.2 Hardware and Software"),
            Block(
                "body",
                "Hardware refers to the physical components of a computer, such as the processor, "
                "memory, disk, keyboard, and display. Software refers to the instructions and data "
                "that tell the hardware what to do. System software manages the computer, while "
                "application software helps users perform specific tasks.",
            ),
        ],
        [
            Block("heading", "2.1 Programming Fundamentals"),
            Block(
                "body",
                "A variable is a named storage location that holds a value. A loop repeats a block "
                "of statements while a condition is true. A function groups statements into a "
                "reusable unit that can accept parameters and return a result.",
            ),
            Block("heading", "2.2 Algorithms and Complexity"),
            Block(
                "body",
                "An algorithm is a finite sequence of steps that solves a problem. Big-O notation "
                "describes how the running time of an algorithm grows as the input size grows. "
                "Common complexity classes include O(1), O(log n), O(n), O(n log n), and O(n^2).",
            ),
            Block(
                "body",
                "This short chapter does not cover computer networks, quantum computing, operating "
                "system internals, or database query optimization. Questions about those topics "
                "should be reported as unsupported by this document.",
            ),
        ],
    ]
    build_pdf(
        SAMPLE_ROOT / "insufficient" / "Insufficient_Evidence_Computing.pdf",
        pages,
        title="Computing Fundamentals: A Short Overview",
        subject="Computing Fundamentals",
    )


def main() -> None:
    networks_pdf()
    data_structures_pdf()
    conflicting_pdf()
    insufficient_pdf()


if __name__ == "__main__":
    main()
