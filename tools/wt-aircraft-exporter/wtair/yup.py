"""Decode the launcher manifest bencoding."""

def read_yup(data):
    offset = 0

    def parse():
        nonlocal offset
        tag = data[offset:offset+1]
        if tag == b"i":
            end = data.index(b"e", offset)
            value = int(data[offset+1:end])
            offset = end + 1
            return value
        if tag in (b"l", b"d"):
            offset += 1
            items = []
            while data[offset:offset+1] != b"e":
                items.append(parse())
            offset += 1
            return items if tag == b"l" else dict(zip(items[::2], items[1::2]))
        colon = data.index(b":", offset)
        size = int(data[offset:colon])
        offset = colon + 1 + size
        return data[colon+1:offset]

    return parse()
