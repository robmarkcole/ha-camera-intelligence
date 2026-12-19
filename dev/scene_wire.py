"""Fixed-size lab-only extension. Only hashes and predictions cross this boundary."""

import hashlib
import struct
from types import SimpleNamespace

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


# Separate allowlist for the generated visit poses, sorted by background and pose.
VISIT_HASHES = (
    "b2ef545e2156a4e68e3dd1382a0447e16fee9c1f6a0534337b2ab547c6468369",
    "2da0dc8c41829f9b81d058c0545c9c86c84bcffdc460790a3213e17034fd1d22",
    "4cb3501c3418737bd5f94b3a9b632c4d596555b5493bc3ac12e6cd5bbb4f894b",
    "1a0b1118df64ed366eeaa97e18c958051dd32591613d8c230f72d72d97cf5ab9",
    "9309ee9500e9b4b97c0c46aebdee0e9bd7bc8e212c5c81e0f3b654174872c199",
    "f86d39726c17ad27e4393ef42965592176e45a44840cd1d74cc4ca57aa5549ab",
    "c790c970c5940a026d2949936d3984f4d19b2a97a861ca348c1397567507863b",
    "a8baf906b41f4c13741f6f7ae90b885e30ca3c362e25825fcefe3cafaa06f21f",
    "8a2c088a76daa5b0b293cfe9f1098e6a1c2c27665a2cdde4aa1578f93e203dcd",
    "16168184c1b414245f68bcbb330a6308890ad12d13bc6e896dbc43f41eeac8f4",
    "3a9e0f6d30606ee7d37b9e383d723b02578f840f18bc45fb48c04c9d47efa0a0",
    "a6ab56db87fc38a56845dbefb39b15d02cb036a56922cbb33bf3726470c18b10",
    "bc2db719ca5de0bf5166d9d7ed0bdd3837dc0d157fea346c68bd7feb38789f90",
    "17c4567ca17821df98ec83c2a0788dd1263b7e2e84228c9a26326a5bcf27b5d9",
    "2ca8e44833f433725609e2b14d84ddff6c4b10d1d09e1180a603605fc1daf33a",
    "922e4f7247bede1eaf58ed21dfe578b82f6d5a3ea28c48ad3fd9ad0844d0b414",
    "9bad480d972b4e727a70d9de135b02402e6b99cd784a0c05ccbb4e33b9e04170",
    "d3f18c608d58c18cbd9c9397af7d72ebbb1ec4f38e492b224d1d218374c2677d",
    "640d7c85d2caeea1955165b2322c9809b5cb2209e25ee3b3b6ee77544d807de0",
    "7b55a4d1e75a8c22b7f6b855ee94f43649cc30ee376cc3c873cfe01cf5abddd3",
    "d1f7333aa8d5d57f5eda518c81a2602fc7311bf375e2a815ffed22ab67e6c2fd",
    "32820c7610be70a6dbb8074d68e80656af6ba8e310c339a3ae89fa8b56ae4469",
    "23e8126d8f97b3687ff010a9d329634b92f9887123258f354ab2fae5a9310bd3",
    "bcebcfe813e9a3f4f2437bc63a94b7f95ef84d2218d7b7b05a041ec5472812fd",
    "3d4a7716888603ceb7ce6456a1a0de3c7e682840fa26c4ebac269ea2b2937a53",
    "811fc41146ebed887f771ec03feb5ca264f9423ee50052b472f6439dd3d45fc7",
    "82e978b23f1ba32b912f40bafa11402059120472dccd5a4647da4d290f8d4c46",
    "ddd808e3991c6ef7089f5b66deaa5530e8644511f72273061cc96881f0d3abd2",
    "bc2c1bfbbdaada60e777b97c7219f1e88a4ea8f09f36591bda1c7312e4f963bf",
    "e1dc1ee37b5262ee8625cfe72dba70079a914d0e15b875ed72884774069cca54",
    "c912e9ae8785ad44d273b49ae00f9b2616bf2c4d235208f986b36d181580f582",
    "5678ff591897b5d65cef3fd50aa897ab8e3ea4e51993806f5051082a1c0a5b8c",
    "41f8ce9a94213cf85dc18efc54f7865291e883801d8508cb7282d97cb45b9a30",
    "fe710d017e0546332dfdc703866ef2b4dc5248f30bbe163b92c6467a8398faed",
    "ac8a33c14daf80e2fbe6ecd1b835f89a9b0c67e7f03dbd073ab87f9011cca8af",
    "a5d761f516b2294be191f0335bf711c000eabb13cbc4801b6e0cf183e8415041",
    "bc51762619ebd6c87186ec93bb334a53e759b4500b418c0d997b5da0a2528d05",
    "0204eb2eff47bafc8d89df4dd50be40884911d3f95be4f354fc679bfb10c4516",
    "461f4120283eae3bfb09129d12bd5f8cd9003fb11ccfe0f4adc9ad3b8ff1c93e",
    "a5259845253eecf48a26e14eb5690e3d4434ba23e57f5e00778c4082b5a20759",
    "4a69cfa0e48098ce93e6e38b9e488c4f7bf38bab383aa479ab92a2b181bfacf1",
    "cbd24989d27cc91e005fe8234d2d592b31d44308f7297d0363d0b938fc93032e",
    "c379246800a368bf22e92c96ee8710070113e4f2d7602a2a364745b24ac9521f",
    "8fe3280a47be5bfe7b5f7eb715168280dbd1b6bf7645a9601f7640c08c86946f",
    "6a70a191a49d4031faf1d03b6d1a130fbf9a9acffe5effcdead2a2b9ac6afef7",
    "89eccc847ef6dc23f9493c5ba75a53354741bd4d507c082b8888c238245fac32",
    "bb648dce6c46d3ecd871b0bb55b0112f5459e28ffd9923face6e9505a2c3d5e3",
    "940137edc76795d86448b200dad8fd27159ff96fd0ac06c55d28be7db5e314b8",
)


def identify(frame):
    return _identify(frame, HASHES)


def identify_visit(frame):
    return _identify(frame, VISIT_HASHES)


def _identify(frame, hashes):
    if not 0 < len(frame) <= 512 * 1024:
        raise ValueError("Invalid scene size")
    digest = hashlib.sha256(frame).hexdigest()
    if digest not in hashes:
        raise ValueError("Unreviewed scene")
    return hashes.index(digest)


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


VISITS = SimpleNamespace(identify=identify_visit, pack=pack)
