"""Compare explicitly paired documentary witnesses of a reconstructed register, offline."""
import argparse
from collections import Counter
from copy import deepcopy
import json
import sys

import gwt_reference_contract as R


def classify(origin, counterpart, review):
    result = dict(independence='undetermined', basis_refs=[])
    if review is None:
        return result
    R.exact_fields(review, 'kind reviewed_at origin_basis_ref counterpart_basis_ref', 'provenance review')
    kind = review['kind']
    R.require(kind in ('shared_transmission', 'separate_original_chain'), 'invalid provenance review kind')
    R.iso(review['reviewed_at'])
    refs = [review['origin_basis_ref'], review['counterpart_basis_ref']]
    R.basis_refs(refs)
    result.update(reviewed_at=review['reviewed_at'], basis_refs=list(dict.fromkeys(refs)))
    provenance = R.reconstruction_provenance(origin, counterpart, refs)
    if kind == 'shared_transmission' and provenance == 'same_transmission':
        result['independence'] = 'same_transmission'
    elif kind == 'separate_original_chain' and provenance == 'independent':
        result['independence'] = 'independent'
    return result


def reference_from(pair):
    R.exact_fields(pair, 'origin counterpart literal note review', 'reconstruction pair')
    origin, counterpart = pair['origin'], pair['counterpart']
    R.validate_reconstruction_witnesses(origin, counterpart)
    comparison = classify(origin, counterpart, pair['review'])
    comparison['counterpart_origin'] = deepcopy(counterpart)
    pointer = dict(relation='reconstruction_to_counterpart', literal=pair['literal'], reading='ambiguous')
    if pair['note'] is not None:
        pointer['note'] = pair['note']
    target = R.reconstruction_target(counterpart)
    return dict(origin=deepcopy(origin), pointer=pointer, target=target, resolution=deepcopy(R.PENDING),
                comparison=comparison)


def scan(doc):
    R.exact_fields(doc, 'schema_version pairs', 'reconstruction manifest')
    R.require(type(doc['schema_version']) is int and doc['schema_version'] == 1, 'expected reconstruction schema 1')
    pairs = doc['pairs']
    R.require(isinstance(pairs, list) and len(pairs) <= 2000, 'invalid reconstruction pair list')
    rows, seen, origins, with_independent = [], set(), set(), set()
    counts = Counter()
    for pair in pairs:
        row = reference_from(pair)
        origin, target = row['origin'], row['target']
        key = R.documentary_label(origin['locator_literal']), R.documentary_label(target['locator_literal'])
        R.require(key not in seen, 'duplicate reconstruction pair')
        seen.add(key)
        origins.add(key[0])
        status = row['comparison']['independence']
        counts[status] += 1
        if status == 'independent':
            with_independent.add(origin['transmission'].casefold())
        rows.append(row)
    manifest = R.validate_manifest(dict(schema_version=1, references=rows))
    return manifest, dict(reconstructions=len(origins), pairs=len(rows),
                          same_transmission=counts['same_transmission'], independent=counts['independent'],
                          undetermined=counts['undetermined'],
                          reconstruction_chains_with_independent_counterpart=len(with_independent))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest')
    parser.add_argument('--private-local', action='store_true', required=True)
    parser.add_argument('--show-references', action='store_true')
    args = parser.parse_args(argv)
    try:
        manifest, counts = scan(R.load_local(args.manifest))
    except (OSError, ValueError):
        print('gwt-reconstructed-refs: invalid or unreadable private manifest; no results emitted', file=sys.stderr)
        return 2
    result = dict(schema_version=1, scope='private local review only; no requests', counts=counts)
    if args.show_references:
        result['references'] = manifest['references']
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
