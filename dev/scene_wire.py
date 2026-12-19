"""Fixed-size lab-only extension. Only hashes and predictions cross this boundary."""

import hashlib
import struct

# Pinned, unique JPEG digests from the reviewed renderer, indexed by scene ID.
HASHES = (
    "286c703fe6064538563a4fe9865b6610ea89f9cde1ef37fa850b54067a54cf63",
    "45db0c7d77017a7425dfa21a867a0575360c30bf2b98b224929372c4cb358fa9",
    "05abf07e05e2c52646272e9cfcc24a682dc3d1b4ca2a60609417af6c645a7e21",
    "27742fd3d1c084be6a2b4390b80bcd734a7e9eb1731537751891605bb498acef",
    "b2ef545e2156a4e68e3dd1382a0447e16fee9c1f6a0534337b2ab547c6468369",
    "31122f227aae3b01921834e6ad67b717da3440320fbfecca5d0ece33bd67686d",
    "88dd0bf63067b815090584b095cfe8368d11b3bb7782cc4d8b7d1aba55b30929",
    "264a8c1b96ad311426c124d01fbd92ebca5a83cabbc1b6da82f1414f900f978f",
    "776b9451636b86377265a20a50cc29fab134a62466dbbe7682faf12dfc5ed26e",
    "3db507fe01131939d394077b4ea4ca78b2afefd7a2498400de982477d524d5e5",
    "d3d1eb44e3f2e5bb853cf23abc41f097b6180f971607455c30514c5535963d6e",
    "61f82fe0ad89db1b13ad9ca5ed6d597677c1493da51777a39b0fa2786a314974",
    "14923763ae575dba68dcc92bb1abb5504494a0b624de7fb0acde23ed8fe7bc2d",
    "ac55b4a67e62f73d2ed44d60a66234f69760af1fcd1eaf617cf49ef7c76b190c",
    "a179612ef06918a9365494aeae817b7c606908c1271639b6d000d2b2c369d249",
    "49fec6b67ec4c3823f4bd2d77b4d6f9e3706164192182928c4a3491ccc7f4a38",
    "0fbaf9c2ca1f03e093de875c66543d42b8753cea965864c132789a536c1b31cb",
    "b0e19bf1ddebc25d7bed60437c235b413da1413f5b9c30a16cb75cb14db6f6f4",
    "ce9a394c06b4e108ab7cff03f6f00399a8772e10521147e75af26ccdc1bbaefa",
    "7433958bb00944e8e4e1c86c11abdd2bda2cc49143c50997a1fe712ae4a50b0b",
    "a9b8f7ed24c18ef20c4ea7613a8960e425bd639ce312ab6ec6dd556c1fe67284",
    "46df5785e9453dea607fa339e222f44e03a5cc40fdda9bbd6e5ee2f3676fb8b1",
    "8fa608d4785852323686a087f0022932c2f23a5ad3584d175b33edc5771b58ca",
    "5499478458382f25d7ec6c327ef2a13c1664ab5496f035a4e27014a5e572099d",
    "bc2db719ca5de0bf5166d9d7ed0bdd3837dc0d157fea346c68bd7feb38789f90",
    "928104776007e3012dda80a3e2462a861dc532d5d05ad58199e7c253fb7c2a8b",
    "8443551462fa65f42ef26534d80888a5d156bdc630e5373f87a244cfd928c4a1",
    "7a07ed0ea9eec7352f5ac553c7e941d071336c0e9d02501e5576030ae81833b5",
    "7f4c04fcad270a127d9565207efbf0cb28791d684e1f725dee2e9c2f0a869120",
    "94a3c67d7f4b43f6e41f98133f3193a92fcdc32cb454ef289ab52b22460d5ed6",
    "a4523c7167deadcdbcdb6a7182711bb389b4ab2dabdff130c043b9eff7755dd2",
    "7b3ced629c8f758ef73bc869740a0886526d3b57590156ab3654a68c6ebedf75",
    "831a7998ab100ac253b22ce0e4723ba478f48a1b8455fdf0f9f09776932b5fa4",
    "f1f5cca2cc18dd363a45f08e4622521ae16a863f2a7e5ddc33efe64aa1fe0389",
    "d6241baa3e2f5374f1aef115134e5e1265152de6bc0fee3f92b0447f6f1521e4",
    "cda83949788c8e4315467683c08a53c7b5ca22792e8fe81a8bf138b9b9add2e2",
    "3d4a7716888603ceb7ce6456a1a0de3c7e682840fa26c4ebac269ea2b2937a53",
    "b74be08c510c7068c95861869783cafda57b6685594409cba7584f0e1bf2ae67",
    "c6cb4a8fd60ba6389588424d7985924957bde0a961338f8cb7acff9b128d67af",
    "39e54da04656ca8215f40646941c19e7e3c9e999c4af0b74bf99036c193bcde3",
    "23508b98593e3dd08ba09ca0c98dd1c5a4b620f58e2d216f34977dc3b91eaae2",
    "21a3747ed989283615fb9f35113fe9e6b757d68d1985defd11c4463f2c0d86b8",
    "b878b3b4af097bcd415a6bc005ce78088bdc4481a685def9e52f0fec2e888988",
    "b9e310226e07338b4901b97168fec242832a01b1bfebf6531ada274e820a8eda",
    "a3dad9ac09168856bfa197bed6801cdaa0e2c837e09b06215381c6337e977309",
    "deba3a7d5f7d246def2db31f81dfaf05fce7f4973600b0fb1ff274d2022a13b1",
    "a3df6bc3443157daccbf6863f45d7682f933bf3901a46dee01de19403bfaf157",
    "7f694ae7a0967ae577f72db57ea56d4c61f400c862f2970426a68398a96c9563",
    "dbd793f620a82cb71345daf1bf7086c985a3b4ec0ef45e1fd2c4d54e19a1e780",
    "857f71bf860dfdd83ff4761fdf0f72eba3976448e853aa54212c21004e8c3c7d",
    "9cb07bf4df674daa99c7de40bf9fea419b9718889ad2a966df3a08e12a4bd99e",
    "790fcace545928d0316d4c88c95d0950f0733fef4df9e7dc3c8cd8b20dfac280",
    "7043bb02967043878b217afd02bcca2439f80bf75b5c9a63695e9307ce9d254c",
    "f9b4ddcfcd477182ad6457b95fe34ea8cbddcf3e961661e81770cf1006ad162b",
    "889bc08eae2f6791aed0a78932fb9700e649af9792f2699fd7d33cfcccc5f358",
    "1f7e4633fd4bae4109efd0fad2b596ae24577a5bc0fe99d43f5ea15bbdfab224",
    "357d477ac0a9a8a404158c717a57f26c95bb59cd42980af7583a28873f4a96c5",
    "a2fc55795174927c4b0f45945fbe07c98f8e07cc8fe848b22aa68a05afd292d3",
    "34e2ed9d17f0f090d1e8876087c8aa26eb2be61048ac4e50cdac1d9f05684f99",
    "dbb3da323b040c90d3c168da4247cd764a0ed926fbe64b333a4ba7e8fbfd866e",
    "a95506a3a03bcedd5323e400df0cf90151d92b2bfa9529b3781994fdd932cf33",
    "e87e77a05b6084472569f5d18f19633726a38ffa337e94482c128d8f0b82bc63",
    "dc1972a50d22349b059bb60a97698dc3b8991f658e125099401117cd5d84659d",
    "9b595a33d794db3fd829bea4d9c1b001182960907d9e76c5ce89bfc380254c30",
)
MAX_QUERIES = 300
RECORD = struct.Struct("!B5f")
COUNT = struct.Struct("!H")
SIZE = COUNT.size + MAX_QUERIES * RECORD.size


def identify(frame):
    if not 0 < len(frame) <= 512 * 1024:
        raise ValueError("Invalid scene size")
    digest = hashlib.sha256(frame).hexdigest()
    if digest not in HASHES:
        raise ValueError("Unreviewed scene")
    return HASHES.index(digest)


def pack(detections):
    if len(detections) > MAX_QUERIES:
        raise ValueError("Too many predictions")
    data = bytearray(SIZE)
    COUNT.pack_into(data, 0, len(detections))
    for index, (label, score, box) in enumerate(detections):
        RECORD.pack_into(data, COUNT.size + index * RECORD.size, label, score, *box)
    return bytes(data)


def unpack(data):
    if len(data) != SIZE:
        raise ValueError("Invalid scene report size")
    (count,) = COUNT.unpack_from(data)
    if count > MAX_QUERIES or any(data[COUNT.size + count * RECORD.size :]):
        raise ValueError("Invalid scene report")
    results = []
    for index in range(count):
        label, score, x1, y1, x2, y2 = RECORD.unpack_from(
            data, COUNT.size + index * RECORD.size
        )
        if (
            label > 1
            or not 0.5 <= score <= 1
            or not (0 <= x1 <= x2 <= 1 and 0 <= y1 <= y2 <= 1)
        ):
            raise ValueError("Invalid prediction")
        results.append((("person", "vehicle")[label], score, (x1, y1, x2, y2)))
    return sorted(results, key=lambda item: -item[1])
