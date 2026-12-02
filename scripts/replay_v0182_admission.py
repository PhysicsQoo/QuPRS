#!/usr/bin/env python3
"""Exact independent admission replay. Never authorizes or publishes."""
from pathlib import Path
from contextlib import contextmanager
import hashlib,json,subprocess,sys,tempfile
from release_acquire import GitHubReadOnly,collect
from release_candidate_policy import compile_policy,verify_release_ready_replay,transport_name
from release_evidence import canonical,load,require,sha
from release_collect import open_zip
from produce_release_seal import assembly_identities,verify_assembly_sources,verify_ready_binding
from prepare_admitted_release import read_request,collect_inputs
from release_delivery import entries,stage_delivery,check_site
from release_seal import verify_staged_assets
from release_solver_chain import verify_inputs,verify_historical_review,MACS,ARCHIVE
from capture_release_toolchain import verify_browser_capture

HEAD="ec442a4fef126179b8e410d727c109f6a65ea792"
TREE="f8160d53a2a70a8c35958d1eacd3138abd40b73e"
READY=dict(schema=1,run_id=46794597698,run_attempt=1,workflow_id=389243652,head_sha=HEAD,event="pull_request")
READY_PINS=json.loads("{\"quprs-wheel-smoke-macos-15-intel-3.12-attempt-1\":[15564815233,\"9870347d26d0a81b31db6ecb301121832b5299cfed2b4724b5399b299156cd1c\"],\"quprs-wheel-smoke-macos-15-intel-3.14-attempt-1\":[15564607511,\"d82af161680a505f57377b16f3b20335ff4045287eb823b0bb0551c3cf70f85c\"],\"quprs-wheel-linkage-ubuntu-24.04-arm-attempt-1\":[15564575616,\"7c1850d3b8c6d2a5b6dbaf61f34c0ca9919eda540bc9cbb2170957500bae1fe7\"],\"pytest-results-xml-macos-15-intel-3.14-attempt-1\":[15564415768,\"3587b7c11da506a914efec3fadd48542505039d27530b2f2e57d243f37160e00\"],\"all-builds-dist-wheels-macos-15-attempt-1\":[15564393329,\"71eb96b843d6dcce1587a82058671e10f928d9010adbe4cfbeac893e7ae48a71\"],\"all-builds-dist-wheels-macos-15-intel-attempt-1\":[15564383205,\"f5e19668957add4b76332a63b08cea60345bcef8fbfd7de19f711bb3f919a626\"],\"pytest-results-xml-ubuntu-latest-3.14-attempt-1\":[15564375380,\"6ac65b9d7c2cf14e08f33be2075de4fe2a8f73419e1d5319a90485ceff78df8a\"],\"pytest-results-xml-ubuntu-24.04-arm-3.11-attempt-1\":[15564375353,\"283cab6c6ab9fdea0e667bdf1ed284a874b5ce13bafe6e144cd80d274349c4cf\"],\"quprs-wheel-linkage-macos-15-intel-attempt-1\":[15564343318,\"85596f293cc79fbdbc9edff2a34e946dd446f9914ce5939bbd0e97531331094f\"],\"quprs-native-rust-source-candidate-attempt-1\":[15564335034,\"f6c2f2b26428cccba3283b0e7fd249418cd7e21ce8835805d6d64b700f46c615\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.13-attempt-1\":[15564326819,\"8cd42ce368bb993feb63237b39b5b08b41e2b9fb0e108f4d8bc4a2e988119f21\"],\"quprs-wheel-smoke-macos-15-3.13-attempt-1\":[15564299035,\"97b138379c50b8d40fdec9c65834c0188611b2ac104e32d81dbd879b874af971\"],\"quprs-wheel-smoke-macos-15-intel-3.13-attempt-1\":[15564274328,\"5f7562aa672fd9d4d84d1b0c56747af56f3202bd4492a4c645c1fd88f332b74c\"],\"pytest-results-xml-ubuntu-latest-3.11-attempt-1\":[15564270917,\"0e3e3715adf272158fcfcb62ec936f52d7b36dae7fbeae610b0ae7e788b580af\"],\"pytest-results-xml-macos-15-3.13-attempt-1\":[15564216477,\"c6107d95d30cf6a2b8df43703d9af113c1e5eaae710432a67c8043e536fc5cd6\"],\"quprs-wheel-smoke-ubuntu-latest-3.13-attempt-1\":[15564062689,\"5ed7ceb20b0b87dc166dc63262f9b25a643bb95c20d5cad38768edc012bfb826\"],\"pytest-results-xml-ubuntu-latest-3.12-attempt-1\":[15564022164,\"4a1a323c4fd14acb4400f26a838b3d0723403006ec32108103a90439a00d100e\"],\"all-builds-dist-wheels-ubuntu-24.04-arm-attempt-1\":[15563986598,\"6ff82321fdf634b92c1a46199fac05772f62fcb5d5c9908ac3aba9b2924d26ab\"],\"pytest-results-xml-macos-15-3.14-attempt-1\":[15563857876,\"abb012a70e529d86abf11474cda16aa86bed6cd0a8cd2821b7ab021c8be45c50\"],\"quprs-wheel-smoke-macos-15-3.12-attempt-1\":[15563848428,\"eda6a663c41bc1e90280deb058e50a699e9a94cf7aac80503ebc6eb6a137ed5d\"],\"quprs-sdist-smoke-ubuntu-latest-3.12-attempt-1\":[15563846823,\"f1e76e1602ec6cfda2e6bfb327ed5e6165ef273f02e2e7d006a8c9b4ff778d8a\"],\"quprs-wheel-smoke-ubuntu-latest-3.14-attempt-1\":[15563842014,\"41bc61010abcdbb71c1ad317a3aa26df98de757364603e9c2ecca5a2fe92570d\"],\"pytest-results-xml-ubuntu-24.04-arm-3.12-attempt-1\":[15563811033,\"92812d8e9e5f9810896c509bfb5508f98282467e3a017f23f0e8e8f0d3bef589\"],\"quprs-wheel-smoke-macos-15-3.11-attempt-1\":[15563803509,\"e2ab68b19e65de44718bae9fad0d010889db26fdc315acd9712ef48797d7443f\"],\"quprs-wheel-smoke-ubuntu-latest-3.11-attempt-1\":[15563747022,\"efbb66873e64482bddfbcc0da6a7d661307e82bfc30b4ba1784ca9632889fc49\"],\"pytest-results-xml-macos-15-3.11-attempt-1\":[15563677809,\"6867042fc2caac778023598f6e803acc34776e4a8d9fb83b325913640fa49dc1\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.14-attempt-1\":[15563562348,\"d159db039b531b72395a06bb116887c9e1109acf8f3bed1c8e7a52dcb053b5cb\"],\"quprs-wheel-linkage-macos-15-attempt-1\":[15563523836,\"9891a8cc2c768cddf965572cc26433acdd2029312f0d75f952099130df5cc73a\"],\"pytest-results-xml-macos-15-intel-3.12-attempt-1\":[15563497500,\"86c852f127cc5e99dd05056b90e16a7db94cdbb22a7e8ff6105452053460cb53\"],\"quprs-crate-admission-attempt-1\":[15563381353,\"52607c9dc3722aa35f8a52334d8aeadd3672ad8be1d90b1670892db5b4b22dff\"],\"pytest-results-xml-ubuntu-24.04-arm-3.13-attempt-1\":[15563366736,\"cf58302b9b4138e874da06d93c197a362efa6fd748b9dc08772c507fc9cc5f20\"],\"pytest-results-xml-macos-15-intel-3.11-attempt-1\":[15563321683,\"66050b291f59f251c3a35e96dedc8fe00dbdc7f16db1e7ad3c0fdd75d042c3d1\"],\"all-builds-dist-sdist-attempt-1\":[15563316785,\"e5f6481cca89dc8e55874f5630806cecbf3265d26bf10bd810d29abb7eef5b25\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.12-attempt-1\":[15563262542,\"ec139df36de43141fc8458e9358c0887158af288260183d635d4cb644d0c4ef6\"],\"quprs-registry-notice-payload-attempt-1\":[15563261841,\"39502eed9fc87b551a747b03357ac6109e6d21cd93836fa49cd1e3d0fc94c028\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.11-attempt-1\":[15563203073,\"2162dd275399c86d6e6b42e47e964c4964637b02e924884192ee47b8cdd484be\"],\"pytest-results-xml-macos-15-intel-3.13-attempt-1\":[15563157036,\"eef39726a4bd153003fc2ffb994c1741d4ccebc676b01b64428f218bc5ae3570\"],\"pytest-results-xml-macos-15-3.12-attempt-1\":[15563147800,\"50bb78a4af0dd88f08795f7d74b24714aae5298f2508be2e4cbdba93a708e6da\"],\"quprs-wheel-linkage-ubuntu-latest-attempt-1\":[15563137455,\"338059be52b33254a84613b59ad3cb8a4f6290bc9a15141b5b164a03b6c1922c\"],\"quprs-sdist-smoke-macos-15-3.12-attempt-1\":[15563128752,\"4a4dca87c03a2dbef74162d67b4614e6dd684fae8ccb8e1f6d94c5cfe0957d30\"],\"pytest-results-xml-ubuntu-latest-3.13-attempt-1\":[15563067602,\"f27b0032d9f345c8cd8e25b901de6fe9a355aef6acf01f833c02b504f1816432\"],\"quprs-wheel-smoke-ubuntu-latest-3.12-attempt-1\":[15563047761,\"9c3468b37a9ea061ff6c278ce6e80a9a98f853925180468ca8590e56875e5d78\"],\"pytest-results-xml-ubuntu-24.04-arm-3.14-attempt-1\":[15563007646,\"91df4d313d4b3bf2afef7712d66595b95f936988d68acf8eb98bba8c897d967c\"],\"quprs-wheel-smoke-macos-15-intel-3.11-attempt-1\":[15562944879,\"2efe8fff9d31658c05c801ad4266448b354df0fa841edfc6550eafa427a2bcbe\"],\"quprs-wheel-smoke-macos-15-3.14-attempt-1\":[15562834306,\"89625d2cb9516e5736ecee63dd5dbd58b09be3645b436f887db835fedcd0a25d\"],\"quprs-release-recipe-attempt-1\":[15562363792,\"86933ca429fc1a5c6bdda7766894337dbef779d09a8bee29519a8625e56774aa\"],\"all-builds-dist-wheels-ubuntu-latest-attempt-1\":[15562304685,\"6d91d2786fb8857903c4e44b7017e431f1e368a2fe9d7770d80299a1eccf1afe\"]}")
POLICIES=json.loads("{\"browser\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46802347083,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"2267aaaf7dd413f2af79e3b1bb498a0825c2d8b0\",\"required_jobs\":[\"Release assembly / exact engineering Browser / core\",\"Release assembly / exact engineering Browser / counter\",\"Release assembly / exact engineering Browser / validate\",\"Verify frozen engineering and assembly identities\"],\"artifacts\":[{\"id\":15566472639,\"name\":\"quprs-v0182-assembly-checkout\",\"zip_sha256\":\"c8b404e9bf8280bbbb3967162ebbe8eff9b3a31e701670ca0384c6be603bc505\",\"job\":\"Verify frozen engineering and assembly identities\",\"upload_step\":\"Retain assembly checkout evidence\"},{\"id\":15567037071,\"name\":\"quprs-core\",\"zip_sha256\":\"eca0539ba7349db118702399a950b032dbab67ed93d5b2680197dd2ee296e1a4\",\"job\":\"Release assembly / exact engineering Browser / core\",\"upload_step\":\"Retain browser core and toolchain evidence\"},{\"id\":15567725401,\"name\":\"quprs-gpmc\",\"zip_sha256\":\"7905dc4a3d168a02cb7663e4d29d5e2d07ee90f70ecd6f7bd753b65f255cc17e\",\"job\":\"Release assembly / exact engineering Browser / counter\",\"upload_step\":\"Retain browser counter and toolchain evidence\"},{\"id\":15567471099,\"name\":\"browser-validation\",\"zip_sha256\":\"99ce428ad15802c8cd841c80f93b10e4d9c297a761a43ac9fd1d9e694d76fc93\",\"job\":\"Release assembly / exact engineering Browser / validate\",\"upload_step\":\"Retain browser validation evidence\"},{\"id\":15567690789,\"name\":\"tested-browser-site\",\"zip_sha256\":\"350ff2e01aaa79133a4e8ea34f3b60ba5e56d1b67b00cab2a7f946e2a0db16f0\",\"job\":\"Release assembly / exact engineering Browser / validate\",\"upload_step\":\"Run actions/upload-artifact@v4\"}]},\"relink\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46804737160,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"74571e53b5fa922ec063af1c049a59643b4d1f49\",\"required_jobs\":[\"Scoped v0.18.2 native MPFR relink (Linux x64)\"],\"artifacts\":[{\"id\":15567264897,\"name\":\"quprs-v0182-native-relink-witness\",\"zip_sha256\":\"00173cb4c5320a1bf0059762d01dfc74303b3fa33b92bda7c91ddc8011cb43d9\",\"job\":\"Scoped v0.18.2 native MPFR relink (Linux x64)\",\"upload_step\":\"Retain exact native relink witness\"}]},\"source\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46806575336,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"3905c27e3fbc6b9b8ed3229750c116e9c8fb25a3\",\"required_jobs\":[\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\"],\"artifacts\":[{\"id\":15569890026,\"name\":\"quprs-v0182-versioned-source-only\",\"zip_sha256\":\"c2d7e694540d4e2dd81be611ca0efb0b411659df10c68c7c48ef605e2fd416f9\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain source-only candidate\"},{\"id\":15569585307,\"name\":\"quprs-v0182-versioned-binding\",\"zip_sha256\":\"21e580ef76697f4d014ece151d242022f08afabd16c8e38d6bc142e9f8bbd083\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain notice-only wheel binding\"},{\"id\":15569720560,\"name\":\"quprs-v0182-browser-byte-replay\",\"zip_sha256\":\"abf91d57bf15dfc545d8e861c6e0dfa80fec3f2436e576b39a9301839d10559e\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain Browser byte replay\"}]},\"recipient\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46810403397,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"66606a909d93c3e8bb76d8a83133238a64ef001c\",\"required_jobs\":[\"Final bound wheel CP312 (linux-arm64)\",\"Final bound wheel CP312 (linux-x64)\",\"Final bound wheel CP312 (macos-arm64)\",\"Final bound wheel CP312 (macos-intel)\",\"Offline source and Browser target graph (no release builds)\",\"Stage immutable v0.18.2 release request candidate\"],\"artifacts\":[{\"id\":15571116026,\"name\":\"quprs-v0182-release-request-candidate\",\"zip_sha256\":\"7d8048dfcfc778e078ac895919c4695dc77df7bbe8a0c4143b68977d7b502a26\",\"job\":\"Stage immutable v0.18.2 release request candidate\",\"upload_step\":\"Retain non-authorizing request candidate\"},{\"id\":15571380472,\"name\":\"quprs-v0182-offline-source-browser-replay\",\"zip_sha256\":\"b6ef94ca54bc967b148a106bb48f54c7b0925cf31bf48aae8ef1b92172254fa2\",\"job\":\"Offline source and Browser target graph (no release builds)\",\"upload_step\":\"Retain exact offline source and Browser replay\"},{\"id\":15571695110,\"name\":\"quprs-v0182-bound-smoke-macos-arm64\",\"zip_sha256\":\"95232c1f452704874fbceeb759a98fd8fc5d368fec5e15eaf13656a19cbf3cbb\",\"job\":\"Final bound wheel CP312 (macos-arm64)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15571390005,\"name\":\"quprs-v0182-bound-smoke-linux-arm64\",\"zip_sha256\":\"7d080695c3671fbec648a259f77cdeb7650221c57cbcf1dfa2bf1d198426fa68\",\"job\":\"Final bound wheel CP312 (linux-arm64)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15570516999,\"name\":\"quprs-v0182-bound-smoke-macos-intel\",\"zip_sha256\":\"aafeda16a5c6876da7a247b22c2b85988fdc746ea1ad3edd2fe25d54b265c287\",\"job\":\"Final bound wheel CP312 (macos-intel)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15569614755,\"name\":\"quprs-v0182-bound-smoke-linux-x64\",\"zip_sha256\":\"dc8a9c52e8eae9d0a8c02503cdf7ef4ad1a6983fed9e6ecaa871a3ef1c420fcd\",\"job\":\"Final bound wheel CP312 (linux-x64)\",\"upload_step\":\"Retain notice-bound install receipt\"}]},\"final\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46813390688,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"ed0c1baed3d5266a56c1bb5815df250ee8e4b56e\",\"required_jobs\":[\"Assemble exact v0.18.2 final delivery (no release builds)\"],\"artifacts\":[{\"id\":15572251001,\"name\":\"quprs-v0182-final-delivery-candidate\",\"zip_sha256\":\"83ae1e1de4b2509a666441ed9d69f334129853aabfdb121f57aaf57577c17702\",\"job\":\"Assemble exact v0.18.2 final delivery (no release builds)\",\"upload_step\":\"Retain exact non-authorizing final delivery candidate\"}]}}")
SCOPES=json.loads("{\"browser\":{\"head_sha\":\"2267aaaf7dd413f2af79e3b1bb498a0825c2d8b0\",\"tree_sha\":\"5b91472e8505251244f037c81592933d089d9ffe\",\"blobs\":{\".github/workflows/fixed-host-solver-validation.yml\":\"31d5cef32145829b9117525a644401924580380c\"}},\"relink\":{\"head_sha\":\"74571e53b5fa922ec063af1c049a59643b4d1f49\",\"tree_sha\":\"70b3b11ae900154a0111901480cf9039950edca8\",\"blobs\":{\".github/workflows/fixed-host-solver-validation.yml\":\"605c3b88a9a44e131418cc64d2cf30d725148f01\",\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\"}},\"source\":{\"head_sha\":\"3905c27e3fbc6b9b8ed3229750c116e9c8fb25a3\",\"tree_sha\":\"9370f1569b73892fc9d8dfb6df394764bf228059\",\"blobs\":{\".github/workflows/fixed-host-solver-validation.yml\":\"9b6776b94399bd64e4fb5997becf5772bb4d5da3\",\"scripts/stage_v0182_source_assembly.py\":\"ba3e9d73ae5dbdfcaacd869937f70b99e9524ac5\",\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\"}},\"recipient\":{\"head_sha\":\"66606a909d93c3e8bb76d8a83133238a64ef001c\",\"tree_sha\":\"4bdd4e7192e54021055e9cbef8db1d37f5eb1e32\",\"blobs\":{\".github/workflows/fixed-host-solver-validation.yml\":\"b809d50844801ec3e828f0e2e4190acb83c8b062\",\"scripts/prepare_browser_core_vendor.py\":\"7b20289c750cbd42997b89510ddc5d6d90c1e4a6\",\"scripts/prepare_external_relink_sources.py\":\"ff108e849ad8b30a6058ecacdcd60229e67bf3cc\",\"scripts/replay_v0182_delivery.py\":\"90e653b1dbcc2304350f94ef1c68b60a2b4d62b8\",\"scripts/stage_v0182_source_assembly.py\":\"ba3e9d73ae5dbdfcaacd869937f70b99e9524ac5\",\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\"}},\"final\":{\"head_sha\":\"ed0c1baed3d5266a56c1bb5815df250ee8e4b56e\",\"tree_sha\":\"8dc4c2ff401cd8cf729bbea25834e4af73cf3ea6\",\"blobs\":{\".github/workflows/fixed-host-solver-validation.yml\":\"5486f1f236788951b23a44cfae5af1af7c34c65c\",\"scripts/prepare_browser_core_vendor.py\":\"7b20289c750cbd42997b89510ddc5d6d90c1e4a6\",\"scripts/prepare_external_relink_sources.py\":\"ff108e849ad8b30a6058ecacdcd60229e67bf3cc\",\"scripts/release_relink_delta.py\":\"09a3c6466d834d2a23763f28a5156e107d104675\",\"scripts/replay_v0182_delivery.py\":\"90e653b1dbcc2304350f94ef1c68b60a2b4d62b8\",\"scripts/stage_v0182_final_delivery.py\":\"72c7a7f371abc3b602e001c60e27f890cb222abf\",\"scripts/stage_v0182_source_assembly.py\":\"ba3e9d73ae5dbdfcaacd869937f70b99e9524ac5\",\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\"}}}")
FINAL_WHEELS={"linux-x64":"7e626472759a6c9ff0fd4dffffae4b6d3c81d93216c6ea90b5946067588e82b8","linux-arm64":"65129ff7d5068cf5baaf249947a57ed4d26d040a0e4a4814b60150f397dd4fb5","macos-intel":"7a646d552cdf58a0ce97363e93caab981f6d22ed092822ab13bbf116c17fac66","macos-arm64":"7c8913a8c96f6962b8c974e5691deaa80e6851e02aa5fae23de20ab4a5a5c539"}

class RetryingReadOnly(GitHubReadOnly):
    """Retry only read-only API transports, never evidence validation failures.

    Every attempt starts at the canonical GitHub API endpoint (fresh redirect).
    Keep stderr classifications, not signed URLs or credentials. A failed
    partial ZIP is discarded; no accepted output may be overwritten.
    """
    def __init__(self, attempts=4, sleep=None):
        import time
        self.attempts=attempts
        self.sleep=sleep or time.sleep

    @staticmethod
    def diagnostic(exc):
        import re
        if isinstance(exc,subprocess.TimeoutExpired):
            return "timeout",True
        raw=exc.stderr or b""
        if isinstance(raw,bytes):raw=raw.decode("utf-8",errors="replace")
        code=re.search(r"HTTP\s+(\d{3})",raw,re.I)
        if code:
            n=int(code.group(1))
            return f"http-{n}",n in (408,429,500,502,503,504,618)
        if re.search(r"rate limit|temporarily unavailable|connection reset|unexpected EOF|TLS handshake|i/o timeout|context deadline|network|could not resolve",raw,re.I):
            return "transport",True
        return "unclassified",True

    def get(self,endpoint,output=None):
        import re
        require(re.fullmatch(r"repos/PhysicsQoo/QuPRS/actions/[A-Za-z0-9_./?=&-]+",endpoint)
                and ".." not in endpoint,"read-only API endpoint")
        if output is not None:
            require(not output.exists(),"refuse to overwrite acquisition")
        for attempt in range(1,self.attempts+1):
            try:
                return super().get(endpoint,output)
            except (subprocess.CalledProcessError,subprocess.TimeoutExpired) as exc:
                kind,retry=self.diagnostic(exc)
                if output is not None and output.exists():output.unlink()
                print("ACQUISITION_TRANSPORT_FAILURE",endpoint,attempt,kind,flush=True)
                if not retry or attempt==self.attempts:
                    raise RuntimeError("read-only acquisition failed: "+endpoint+" "+kind) from None
                self.sleep(min(2**attempt,8))
        raise AssertionError("unreachable acquisition retry")

def test_transport_recovery():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as tmp:
        out=Path(tmp)/"artifact.zip";calls=[]
        endpoint="repos/PhysicsQoo/QuPRS/actions/artifacts/123/zip"
        def get(_self,route,output=None):
            calls.append(route)
            if len(calls)==1:
                output.write_bytes(b"partial")
                raise subprocess.CalledProcessError(1,["gh"],stderr=b"HTTP 618 signed redirect")
            require(not output.exists(),"partial file was not removed")
            output.write_bytes(b"complete")
        with patch.object(GitHubReadOnly,"get",get):
            RetryingReadOnly(sleep=lambda _:None).get(endpoint,out)
        require(out.read_bytes()==b"complete" and calls==[endpoint,endpoint],"fresh API retry")
        with patch.object(GitHubReadOnly,"get",side_effect=subprocess.CalledProcessError(1,["gh"],stderr=b"HTTP 403")) as p:
            try:RetryingReadOnly(sleep=lambda _:None).get("repos/PhysicsQoo/QuPRS/actions/jobs/123/logs")
            except RuntimeError:pass
            else:raise AssertionError("403 accepted")
            require(p.call_count==1,"terminal error retried")
        with patch.object(GitHubReadOnly,"get",side_effect=subprocess.TimeoutExpired(["gh"],300)) as p:
            try:RetryingReadOnly(attempts=2,sleep=lambda _:None).get("repos/PhysicsQoo/QuPRS/actions/jobs/123/logs")
            except RuntimeError:pass
            else:raise AssertionError("timeout accepted")
            require(p.call_count==2,"bounded retries")
        try:RetryingReadOnly().get(endpoint,out)
        except ValueError:pass
        else:raise AssertionError("existing output overwritten")
    print("ACQUISITION_TRANSPORT_RECOVERY_TEST_PASS",flush=True)


class LogReadOnly(RetryingReadOnly):
    """Read the exact job-log bytes via the REST redirect, not gh's log transport.

    Token is sent only to api.github.com; never to the signed storage endpoint.
    No redirect URLs, response bodies on error, or credentials enter diagnostics.
    """
    @staticmethod
    def storage_url(url):
        from urllib.parse import urlsplit
        p=urlsplit(url)
        return (p.scheme=="https" and not p.username and not p.password
                and p.port in (None,443) and not p.fragment
                and bool(p.hostname) and any(p.hostname.endswith(s) for s in
                (".blob.core.windows.net",".githubusercontent.com",".actions.githubusercontent.com",".github.com")))

    def log_once(self,endpoint):
        import os,urllib.request,urllib.error
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):return None
        token=os.environ.get("GH_TOKEN")
        require(bool(token),"GH_TOKEN absent")
        opener=urllib.request.build_opener(NoRedirect())
        url="https://api.github.com/"+endpoint
        for hop in range(5):
            headers={"User-Agent":"QuPRS exact evidence replay","Accept":"application/vnd.github+json"}
            if hop==0:
                headers.update(Authorization="Bearer "+token,**{"X-GitHub-Api-Version":"2022-11-28"})
            else:require(self.storage_url(url),"untrusted log redirect host")
            try:
                response=opener.open(urllib.request.Request(url,headers=headers,method="GET"),timeout=60)
            except urllib.error.HTTPError as e:
                try:
                    if e.code in (301,302,303,307,308):
                        url=e.headers.get("Location","")
                        require(self.storage_url(url),"untrusted log redirect")
                        continue
                    raise LogTransportError("http-"+str(e.code),e.code in (408,429,500,502,503,504,618)) from None
                finally:e.close()
            except (urllib.error.URLError,TimeoutError,OSError) as e:
                raise LogTransportError(type(e).__name__,True) from None
            with response:
                require(response.status==200,"unexpected log response")
                try:raw=response.read(64*1024*1024+1)
                except (OSError,TimeoutError,EOFError) as e:
                    raise LogTransportError(type(e).__name__,True) from None
                require(0<len(raw)<=64*1024*1024,"log size")
                require(not raw.startswith((b"<!DOCTYPE html",b"<html",b"PK\\x03\\x04")),"unexpected log payload")
                return raw
        raise ValueError("too many log redirects")

    def get(self,endpoint,output=None):
        import re
        if not re.fullmatch(r"repos/PhysicsQoo/QuPRS/actions/jobs/[0-9]+/logs",endpoint):
            return super().get(endpoint,output)
        require(output is None,"unexpected log output")
        for attempt in range(1,self.attempts+1):
            try:
                raw=self.log_once(endpoint)
                print("EXACT_JOB_LOG_GET_PASS",endpoint,len(raw),flush=True)
                return raw
            except LogTransportError as e:
                print("LOG_HTTP_TRANSPORT_FAILURE",endpoint,attempt,e.kind,flush=True)
                if not e.retry or attempt==self.attempts:
                    raise RuntimeError("log REST download failed: "+endpoint+" "+e.kind) from None
                self.sleep(min(2**attempt,8))
        raise AssertionError("unreachable log retry")


class LogTransportError(Exception):
    def __init__(self,kind,retry):
        self.kind=kind
        self.retry=retry


def test_log_transport():
    from unittest.mock import patch
    import urllib.request,urllib.error,io,os
    from email.message import Message
    url="https://test.blob.core.windows.net/logs/example?sig=mock"
    headers=Message();headers["Location"]=url
    calls=[]
    class Response(io.BytesIO):
        status=200
    class Opener:
        def open(self,req,timeout):
            calls.append(req)
            if len(calls)==1:raise urllib.error.HTTPError(req.full_url,302,"Found",headers,io.BytesIO())
            return Response(b"exact log bytes")
    with patch.dict(os.environ,{"GH_TOKEN":"mock-test-token"}),patch.object(urllib.request,"build_opener",return_value=Opener()):
        require(LogReadOnly().log_once("repos/PhysicsQoo/QuPRS/actions/jobs/123/logs")==b"exact log bytes","log bytes")
    require(calls[0].get_header("Authorization")=="Bearer mock-test-token" and calls[1].get_header("Authorization") is None,"redirect authorization isolation")
    for bad in ("http://test.blob.core.windows.net/a","https://evil.example/a","https://test.blob.core.windows.net.evil.example/a","https://user@test.blob.core.windows.net/a"):
        require(not LogReadOnly.storage_url(bad),"unsafe redirect")
    with patch.object(LogReadOnly,"log_once",side_effect=[LogTransportError("http-618",True),b"verified"]) as p:
        require(LogReadOnly(sleep=lambda _:None).get("repos/PhysicsQoo/QuPRS/actions/jobs/123/logs")==b"verified" and p.call_count==2,"fresh log redirect retry")
    print("LOG_REST_TRANSPORT_TEST_PASS",flush=True)


def main(root,out):
    require(subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()==HEAD and subprocess.check_output(["git","rev-parse","HEAD^{tree}"],text=True).strip()==TREE,"frozen engineering checkout")
    require(not subprocess.check_output(["git","status","--porcelain","--untracked-files=no"]),"dirty engineering checkout")
    root.mkdir();out.mkdir()
    test_transport_recovery()
    test_log_transport()
    api=LogReadOnly()
    ready=compile_policy(api,READY,sha(canonical(READY)))
    require({r["name"]:[r["id"],r["zip_sha256"]] for r in ready["artifacts"]}==READY_PINS,"independent Ready inventory")
    policies={"ready":ready,**POLICIES};scopes={}
    for label,row in SCOPES.items():
        rev=row["head_sha"];files={}
        for n,h in row["blobs"].items():
            require(subprocess.check_output(["git","rev-parse",rev+":"+n],text=True).strip()==h,"reviewed assembly blob "+n)
            files[n]=sha(subprocess.check_output(["git","show",rev+":"+n]))
        scopes[label]=dict(head_sha=rev,tree_sha=row["tree_sha"],files=files)
    heads={k:v["head_sha"] for k,v in policies.items()}
    assembly=dict(acquisition_policies=policies,assembly=scopes)
    assembly_identities(assembly,dict(head_sha=HEAD,acquisition_heads=heads));verify_assembly_sources(assembly,HEAD)
    receipts={};acquired={}
    for label,policy in policies.items():
        acquired[label]=root/label
        receipts[label]=collect(api,policy,acquired[label])
        print("EXACT_ACQUISITION_PASS",label,len(receipts[label]["artifacts"]),sha(canonical(receipts[label])),flush=True)
    ready_request=dict(schema=1,head_sha=HEAD,revision=HEAD,tree=TREE,run_id=READY["run_id"],run_attempt=1,workflow_id=READY["workflow_id"],acquisition_sha256=sha(canonical(receipts["ready"])))
    facts=verify_release_ready_replay(acquired["ready"],ready_request,sha(canonical(ready_request)),require_complete_science=False,require_resolved_dependencies=True)
    require(facts["status"]=="RELEASE_READY_REPLAY_VERIFIED_ONLY" and len(facts["source"])==16,"Ready replay")
    native=facts["native_chain"]
    print("RELEASE_READY_EXISTING_EVIDENCE_REPLAY_PASS",len(facts["source"]),len(native["wheels"]),flush=True)
    def pin(label,aid):
        row,=[r for r in receipts[label]["artifacts"] if r["id"]==aid]
        return dict(artifact_id=aid,run_id=receipts[label]["run_id"],zip_sha256=row["zip_sha256"])
    @contextmanager
    def archive(p,_root,label):
        rows=[(acquired[k],r,rec["run_id"]) for k,rec in receipts.items() for r in rec["artifacts"] if r["id"]==p["artifact_id"]]
        require(len(rows)==1,"archive producer "+label)
        folder,row,run_id=rows[0]
        require(p["run_id"]==run_id and p["zip_sha256"]==row["zip_sha256"],"archive pin "+label)
        with (folder/f'{row["id"]}.zip').open("rb") as stream:
            require(hashlib.file_digest(stream,"sha256").hexdigest()==p["zip_sha256"],"archive bytes "+label)
            stream.seek(0)
            with open_zip(stream) as z:yield z
    a=dict(version="0.18.2",distribution_authorized=False,publication_authorized=False,
           request={**pin("recipient",15571116026),"sha256":"f0e17d960545d4dec56a8bd9cf779d04fb31934604176cb123e5b65031ca4841"},
           delivery={**pin("final",15572251001),"sha256":"f92b3a1df821e52310c0c9dfa4cffeadd8999e218385b77dad119e926bbf6180",
                     "guide_sha256":"f1506c8d6e8d0a02b9b4acbe5602053593d1c8e7bc94edb5523d20adffc8504a",
                     "browser_sha256":"0e32868a43eee394e3c7d5327e5073e0d7fd2e1bc74e8290503db8c6ded2f9ec","browser_source_revision":HEAD,
                     "external_relink_delta_sha256":"947d821fdae90e67fcd50285b150fc4de00c556ded338ce28567962aa8ca5430"},
           input_runs=dict(binding=46806575336,source=46806575336,relink=46804737160,sdist=46794597698),
           crate={**pin("ready",native["crate"]["artifact_id"]),"sha256":native["crate"]["sha256"],"rust_toolchain":native["crate"]["rust_toolchain"]},
           source_delivery_url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-only-candidate.tar.gz",
           source_guide_url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-delivery.zip")
    with tempfile.TemporaryDirectory(prefix="quprs-exact-admission-") as tmp:
        tmp=Path(tmp);stage=tmp/"stage"
        r,request_raw=read_request(a,tmp,return_raw=True,archive_reader=archive)
        require(r["revision"]==r["dev_revision"]==HEAD and r["engineering_tree"]==TREE and r["producer_run"]==READY["run_id"] and r["final_smoke_run"]==46810403397 and r["native_relink_run"]==46804737160 and r["source_relink_run"]==46806575336,"request identities")
        for key,label,aid in [("binding","source",15569585307),("source","source",15569890026),("relink","relink",15567264897),("sdist","ready",15563316785)]:
            p=pin(label,aid);require(r["inputs"][key]=={k:p[k] for k in ("artifact_id","zip_sha256")},"request input "+key)
        require(r["source_archive"]["sha256"]=="7dbd915c7db7939b5bd9fd722a49bb5bdd663bb3b02fad1ba6f7dea355449ea2","source hash")
        collect_inputs(a,r,stage,tmp,archive_reader=archive)
        (stage/"source/release-request.json").write_bytes(request_raw)
        with archive(pin("source",15569585307),tmp,"binding") as z:binding=load(z.read("versioned-binding.json"))
        transitions=verify_ready_binding(r,native,acquired["ready"],receipts["ready"],stage,binding)
        require(len(transitions)==4,"four notice transitions")
        with archive(pin("recipient",15571380472),tmp,"offline") as z:
            raw=z.read("offline-source-browser-replay.json");off=load(raw)
            require(sha(raw)==r["offline_source_browser_receipt_sha256"] and off["status"]=="V0182_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS" and off["source_revision"]==HEAD and off["engineering_tree"]==TREE and off["source_archive_sha256"]==r["source_archive"]["sha256"] and off["native_source_sha256"]==native["source"]["sha256"] and off["crate"]["sha256"]==native["crate"]["sha256"],"offline replay")
        smokes={"linux-x64":15569614755,"linux-arm64":15571390005,"macos-intel":15570516999,"macos-arm64":15571695110}
        for name,row in r["wheels"].items():
            with archive(pin("recipient",smokes[row["platform"]]),tmp,"smoke") as z:
                smoke=load(z.read("receipt.json"))
                require(smoke==dict(status="BOUND_WHEEL_INSTALLED_PASS",platform=row["platform"],sha256=row["sha256"],distribution_authorized=False),"notice bound smoke")
            j,=[v for v in receipts["recipient"]["artifacts"] if v["id"]==smokes[row["platform"]]]
            require(j["job_id"]==row["smoke_job_id"],"notice smoke producer")
        print("READY_TO_NOTICE_BOUND_REPLAY_PASS",len(transitions),flush=True)
        with archive(a["delivery"],tmp,"final") as z:
            d=stage_delivery(a,r,z,stage,review_only=True)
        require({v["platform"]:v["sha256"] for v in d["wheels"].values()}==FINAL_WHEELS,"independent final wheel pins")
        with archive(pin("browser",15567690789),tmp,"tested-browser") as z:tested=entries(z)
        final=check_site((stage/"source"/d["browser"]["name"]).read_bytes(),d)
        require(set(tested)<=set(final) and {n for n,b in tested.items() if b!=final[n]}=={"NOTICE.md"} and final["NOTICE.md"].startswith(tested["NOTICE.md"]),"tested browser mutation")
        wasm={n:sha(b) for n,b in tested.items() if n.endswith(".wasm")}
        require(wasm==d["browser"]["wasm"] and len(wasm)==4,"tested WASM")
        with archive(pin("browser",15567471099),tmp,"browser-validation") as z:
            for c,names in [("browser-core",["pkg/quprs_web_bg.wasm"]),("browser-counter",["engines/gpmc.wasm","engines/phase.wasm"])]:
                verify_browser_capture(load(z.read(c+"-toolchain.json")),c,HEAD,TREE,{n:wasm[n] for n in names})
            raw=z.read("upstream-rawmocs-wasm-provenance.json");up=load(raw);rp=load(Path("scripts/web/rawmocs-release.json").read_bytes())
            require(sha(raw)==rp["assets"]["wasm-provenance.json"]["sha256"] and up["revision"]==rp["revision"] and up["distribution_sha256"]["rawmocs.wasm"]==next(h for n,h in wasm.items() if n.endswith("/rawmocs.wasm")),"RaWMoCS upstream")
        solver={}
        for os,w in native["wheels"].items():
            aid=w["linkage_artifact_id"];row,=[x for x in receipts["ready"]["artifacts"] if x["id"]==aid]
            log=api.get(f'repos/PhysicsQoo/QuPRS/actions/jobs/{row["job_id"]}/logs')
            require(sha(log)==row["job_log_sha256"],"solver log")
            with archive(pin("ready",aid),tmp,"solver") as z:
                solver[os]=verify_inputs(os,load(z.read("toolchain-environment.json")),w["native"],load(z.read("native-linkage.json")),log,Path("."),z.read(ARCHIVE) if os in MACS else None)
        for name in ("gpmc","ganak"):verify_historical_review(load(Path(f"releases/upstream-{name}-toolchain.json").read_bytes()),name,solver)
        assets={}
        for folder,names in [("python",list(r["wheels"])+[r["sdist"]["name"]]),("native",[native["crate"]["name"]]),("source",[r["source_archive"]["name"],"quprs-v0.18.2-source-delivery.zip",d["browser"]["name"]])]:
            for n in names:
                p=stage/folder/n
                with p.open("rb") as f:h=hashlib.file_digest(f,"sha256").hexdigest()
                expected=(d["wheels"][n]["sha256"] if n in d["wheels"] else r["sdist"]["sha256"] if n==r["sdist"]["name"] else native["crate"]["sha256"] if n==native["crate"]["name"] else r["source_archive"]["sha256"] if n==r["source_archive"]["name"] else a["delivery"]["guide_sha256"] if n.endswith("source-delivery.zip") else a["delivery"]["browser_sha256"])
                require(h==expected,"final staged distribution "+n)
                assets[n]=dict(sha256=h,bytes=p.stat().st_size,partition=folder)
        require(len(assets)==9,"final distributions")
        result=dict(schema=1,status="ASSEMBLY_ADMISSION_REPLAY_VERIFIED_ONLY",repository="PhysicsQoo/QuPRS",head_sha=HEAD,tree_sha=TREE,acquisition_policies=policies,assembly=scopes,acquisition_pins={k:sha(canonical(v)) for k,v in receipts.items()},ready_request=ready_request,release_ready_replay_sha256=sha(canonical(facts)),notice_binding=transitions,solver_chain=solver,delivery=a,assets=assets,wasm=wasm,request_sha256=a["request"]["sha256"],distribution_authorized=False,publication_authorized=False,owner_review="PENDING",protected_seal="PENDING")
        (out/"admission-replay.json").write_bytes(canonical(result)+b"\n")
        (out/"release-ready-replay.json").write_bytes(canonical(facts)+b"\n")
        for label,rec in receipts.items():(out/(label+"-acquisition.json")).write_bytes(canonical(rec)+b"\n")
        print("ASSEMBLY_ADMISSION_REPLAY_VERIFIED_ONLY",sha(canonical(result)),len(assets),"artifacts",sum(len(r["artifacts"]) for r in receipts.values()),flush=True)

if __name__=="__main__":main(*(Path(x).resolve() for x in sys.argv[1:]))
