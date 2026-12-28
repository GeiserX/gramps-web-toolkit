`gwt-fscache` only reuses bodies that match the request, the size and the fingerprint of their metadata; an old entry without those checks, truncated or mixed in counts as a cache miss.
