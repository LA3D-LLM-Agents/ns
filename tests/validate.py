"""Offline ontology/profile checks. Examples are proposed metadata, not live results."""

import json
import hashlib
from pathlib import Path

from owlrl import DeductiveClosure, OWLRL_Semantics
from pyshacl import validate
from rdflib import DCAT, DCTERMS, FOAF, OWL, RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

ROOT = Path(__file__).resolve().parents[1]
ECO = Namespace("https://la3d-llm-agents.github.io/ns/eco#")
EX = Namespace("urn:eco:example:")
ontology = Graph().parse(ROOT / "eco.ttl")
shapes = Graph().parse(ROOT / "eco-discovery-shapes.ttl")
example = Graph().parse(ROOT / "tests/discovery-example.ttl")
assert (ROOT / "eco").read_bytes() == (ROOT / "eco.ttl").read_bytes()
assert (ROOT / "versions/0.4.0/eco.ttl").read_bytes() == (ROOT / "eco.ttl").read_bytes()
assert (ROOT / "versions/0.4.0/eco-discovery-shapes.ttl").read_bytes() == (
    ROOT / "eco-discovery-shapes.ttl"
).read_bytes()
assert list(ontology.objects(None, OWL.versionInfo)) == [Literal("0.4.0")]
assert not list(ontology.triples((None, OWL.imports, None)))
for name, digest in {
    "eco.ttl": "b3e2263425c99758515980ad0f71737991882f72771ed064c0b5303b3304a70a",
    "eco-discovery-shapes.ttl": "2a45a1ce3ef23f04fc3570438a120d61d2156b1d94ca2de9e167b6ad10b6a8ea",
}.items():
    assert hashlib.sha256((ROOT / "versions/0.2.0" / name).read_bytes()).hexdigest() == digest
for name, digest in {
    "eco.ttl": "ebaef2e8391b26d40ca3b453d5856f3183f493d48b0493641933080da030d4ba",
    "eco-discovery-shapes.ttl": "e32e8872c22130b0d8341d1e7dd438d947a7cd2d6081a9541c514d16a4ffc5be",
}.items():
    assert hashlib.sha256((ROOT / "versions/0.3.0" / name).read_bytes()).hexdigest() == digest
# No PAD domain classes or properties are copied into fabric.
assert not any(str(s).startswith("https://pad.crc.nd.edu/") for s in ontology.subjects())
assert (ECO.hasCapability, RDFS.domain, ECO.Participant) in ontology
assert (ECO.hasCapability, OWL.inverseOf, ECO.providedBy) in ontology


def check(graph, expected, name):
    conforms, _, report = validate(
        graph, shacl_graph=shapes, ont_graph=ontology, inference="rdfs", do_owl_imports=False
    )
    assert conforms == expected, name + "\n" + report
    return name


passed = [check(example, True, "valid-discovery-with-unknown-maturity")]
# Full OWL-RL test catches unintended inverse/domain classification.
closure = example + ontology
DeductiveClosure(OWLRL_Semantics).expand(closure)
assert (EX.wiki, RDF.type, ECO.Participant) in closure
assert (EX.wiki, RDF.type, ECO.Connector) not in closure
assert (EX.dictionary, RDF.type, ECO.Ontology) not in closure
assert (EX.schema, RDF.type, ECO.Ontology) not in closure
assert (EX.ssh, RDF.type, ECO.CredentialRequirement) not in closure
assert (EX.card, RDF.type, ECO.ServiceEndpoint) not in closure
assert (EX.agent, RDF.type, ECO.Bundle) not in closure
assert (EX.agent, RDF.type, ECO.Connector) not in closure
passed.append("owl-role-separation")
query_results = {}
for path in sorted((ROOT / "tests/queries").glob("*.rq")):
    result = closure.query(path.read_text())
    assert bool(result), path.name
    query_results[path.name] = True

assert len(query_results) == 11

METHOD = EX["wiki-method"]
SCOPE = "https://auth.globus.org/scopes/facd7ccc-c5f4-42aa-916b-a0e270e2c2a9/all"
for label, value in [
    ("url-scope", SCOPE),
    ("urn-scope", "urn:globus:auth:scope:transfer.api.globus.org:all"),
]:
    graph = Graph()
    for triple in example:
        graph.add(triple)
    graph.remove((EX["upload-scope"], ECO.accessTarget, None))
    graph.add((EX["upload-scope"], ECO.accessTarget, Literal(value)))
    passed.append(check(graph, True, "access-target-" + label))

mutations = [
    (
        "contradictory-stdio-execution",
        [(EX.schema, ECO.executionLocation, None)],
        [(EX.schema, ECO.executionLocation, ECO.ResourceSide)],
    ),
    ("missing-provider", [(EX.cards, ECO.providedBy, EX.pad)], []),
    ("http-mcp-without-url", [(EX["pad-mcp"], ECO.serviceURL, None)], []),
    (
        "stdio-with-fake-url",
        [],
        [
            (
                EX["local-direct"],
                ECO.serviceURL,
                Literal("https://localhost/mcp", datatype=XSD.anyURI),
            )
        ],
    ),
    (
        "wrong-transport",
        [(EX["pad-mcp"], ECO.transport, None)],
        [(EX["pad-mcp"], ECO.transport, Literal("unknown"))],
    ),
    ("missing-semantic-invocation-context", [(EX.schema, ECO.invokedThrough, None)], []),
    ("semantic-entrypoint-with-no-route", [(EX.schema, ECO.toolName, None)], []),
    ("missing-access-mechanism", [(EX.ssh, ECO.accessMechanism, None)], []),
    (
        "credential-property-in-prerequisite",
        [],
        [(EX.ssh, URIRef("urn:example:password"), Literal("test-placeholder"))],
    ),
    ("resource-without-access-guide", [(EX.wiki, ECO.hasAccessGuide, None)], []),
    ("resource-without-short-description", [(EX.pad, DCTERMS.abstract, None)], []),
    (
        "resource-with-two-full-descriptions",
        [],
        [(EX.wiki, DCTERMS.description, Literal("A second description."))],
    ),
    ("resource-typed-as-agent", [], [(EX.wiki, RDF.type, ECO.Agent), (EX.wiki, ECO.hasCard, EX.card)]),
    ("resource-without-description-record", [(EX["wiki-record"], FOAF.primaryTopic, None)], []),
    ("record-without-source-revision", [(EX["wiki-source"], DCTERMS.hasVersion, None)], []),
    ("record-without-method", [(EX["wiki-record"], DCTERMS.conformsTo, None)], []),
    ("record-method-without-version", [(METHOD, DCTERMS.hasVersion, None)], []),
    ("record-method-without-name", [(METHOD, DCTERMS.title, None)], []),
    ("record-without-date", [(EX["wiki-record"], DCTERMS.modified, None)], []),
    (
        "two-records-for-one-resource",
        [],
        [(EX["second-record"], RDF.type, DCAT.CatalogRecord), (EX["second-record"], FOAF.primaryTopic, EX.wiki)],
    ),
    ("guide-without-version", [(EX["wiki-guide"], DCTERMS.hasVersion, None)], []),
    (
        "requirement-link-on-requirement",
        [],
        [(EX["wiki-write"], ECO.capabilityRequiresAccess, EX["upload-scope"])],
    ),
    (
        "two-targets-on-one-requirement",
        [],
        [(EX["upload-scope"], ECO.accessTarget, Literal("example.auth0.com"))],
    ),
    *[
        (
            "access-target-" + label,
            [(EX["upload-scope"], ECO.accessTarget, None)],
            [(EX["upload-scope"], ECO.accessTarget, Literal(value))],
        )
        for label, value in [
            ("with-query", SCOPE + "?access_token=abc"),
            ("with-userinfo", "https://user:secret@auth.globus.org/scopes/x/all"),
            ("with-fragment", SCOPE + "#id_token=abc"),
            ("over-http", SCOPE.replace("https:", "http:")),
            ("with-trailing-newline", SCOPE + "\n"),
            ("token-with-trailing-newline", "images:upload\n"),
        ]
    ],
    (
        "credential-bearing-url",
        [(EX["pad-mcp"], ECO.serviceURL, None)],
        [
            (
                EX["pad-mcp"],
                ECO.serviceURL,
                Literal("https://user:secret@example.org/mcp", datatype=XSD.anyURI),
            )
        ],
    ),
]
for name, removals, additions in mutations:
    graph = Graph()
    for triple in example:
        graph.add(triple)
    for triple in removals:
        graph.remove(triple)
    for triple in additions:
        graph.add(triple)
    passed.append(check(graph, False, name))

# Legacy vocabulary remains loadable; its separate maturity/answer policy is not
# silently applied to the new discovery-only profile.
Graph().parse(ROOT / "eco-shapes.ttl")
print(
    json.dumps(
        {
            "version": "0.4.0",
            "ontology_triples": len(ontology),
            "classes": len(set(ontology.subjects(RDF.type, OWL.Class))),
            "checks": passed,
            "competency_queries": query_results,
        },
        indent=2,
    )
)
