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

HEAD="56ab39304403829b20e26dfa0ef045be57938f25"
TREE="4230cd3c81fd970819958564a8abdc8b3f312842"
READY=dict(schema=1,run_id=46845999924,run_attempt=1,workflow_id=389243652,head_sha=HEAD,event="pull_request")
READY_PINS=json.loads("{\"quprs-wheel-smoke-macos-15-intel-3.12-attempt-1\":[15588536039,\"217faeb6fcdb6f0c792670c09024268d9c7dae0f031e0d5914783c3e86a5ce6c\"],\"quprs-wheel-smoke-macos-15-intel-3.14-attempt-1\":[15586709329,\"cbb059feb2e53784d67fd326860e0d19592fe645e0a8b355965545090b7321a7\"],\"quprs-wheel-linkage-ubuntu-24.04-arm-attempt-1\":[15586268004,\"0da7b864b445a4eb304bbe25b4cd0ddeb0d21387d0dafc4b69c33762f47afee8\"],\"pytest-results-xml-macos-15-intel-3.14-attempt-1\":[15587770808,\"046267adcfa6f1ac89389032d5d6d062cc6f96e8fbd86248ef958e58e19a1bc6\"],\"all-builds-dist-wheels-macos-15-attempt-1\":[15588500268,\"fb4dda1d2cb4660124fb3df17404fb4a20afe192cb9ed048905ed6340627d66b\"],\"all-builds-dist-wheels-macos-15-intel-attempt-1\":[15587940960,\"83cd8a8062033656025111b820abf71c4f9bcd28cca2a4b4c03789c8cdabd3e5\"],\"pytest-results-xml-ubuntu-latest-3.14-attempt-1\":[15587437134,\"1a7ca92cf9a19ba5d71ed7b9cfa470947ea4ecc1b33282649826c2eb46427d60\"],\"pytest-results-xml-ubuntu-24.04-arm-3.11-attempt-1\":[15586841591,\"123eaa057f40144d0ac54d5b2895701bceb2c2453b06dbda4db27e3da8995504\"],\"quprs-wheel-linkage-macos-15-intel-attempt-1\":[15588195347,\"4bec77a70bd0d92597a2994363693eca58c9c7e49f200f01070d5f45b48fdd9f\"],\"quprs-native-rust-source-candidate-attempt-1\":[15587012845,\"b4f43ab2e8b97a8d4f839b2aa30bac72e4d49d8fe8e4823a147463be902f69c4\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.13-attempt-1\":[15587741791,\"6143c1437f8fc9802585c34be71ebefe07a7b1242adead1ebd796ca0224cc326\"],\"quprs-wheel-smoke-macos-15-3.13-attempt-1\":[15588580288,\"aa0d4c0d26bcc696d5c7d6638691f2b27f8e3c163e0aaf8ba7b7c0c73039dcc9\"],\"quprs-wheel-smoke-macos-15-intel-3.13-attempt-1\":[15586684337,\"aafb5e1908ae9a6c74bdebc7362fe82856c759c4149539e5de4d12fe685fd970\"],\"pytest-results-xml-ubuntu-latest-3.11-attempt-1\":[15587326216,\"81f88c44ed0f6bb7d5e889a8e0f87459af69382532fa03d9d153b2b7a313b873\"],\"pytest-results-xml-macos-15-3.13-attempt-1\":[15585524904,\"da7081618f86d07fa7dde852cd796f8f5853e9020b3541f9dcdae5ab3cae72b1\"],\"quprs-wheel-smoke-ubuntu-latest-3.13-attempt-1\":[15586482913,\"49bb6c7dc76348882a5cdfd9abbab5c72c628e26e542af7620d761fd585a5569\"],\"pytest-results-xml-ubuntu-latest-3.12-attempt-1\":[15586582221,\"b0909321aac36239b1bd5bfafde904228a666d6b622224b1932a9ca33c120aac\"],\"all-builds-dist-wheels-ubuntu-24.04-arm-attempt-1\":[15587492953,\"8dea4e5b631a0b5b88d296a433d9e8c15369b6b49a251fdb2f82882a44c4d5fb\"],\"pytest-results-xml-macos-15-3.14-attempt-1\":[15586314907,\"d19d758856e5073d9fbc0777daeb728c8001287bc2cef81a8c0221e8827d368e\"],\"quprs-wheel-smoke-macos-15-3.12-attempt-1\":[15587263265,\"60350d6ca698e47d1683f07a007339bcb25ae51d38b5d9619e3fcd41fc5dab47\"],\"quprs-sdist-smoke-ubuntu-latest-3.12-attempt-1\":[15587171998,\"b6e692e405533d73545cce88f7c16a1be5dd34ceb516642dd3a2536afeb95e7f\"],\"quprs-wheel-smoke-ubuntu-latest-3.14-attempt-1\":[15586268455,\"7d7105c9579e3d14357090db3187cd75a09dd090bf69be2be6795c03213008c8\"],\"pytest-results-xml-ubuntu-24.04-arm-3.12-attempt-1\":[15586801679,\"ff1eecc2fa0b90a935d0c150800c46b40b5f93547287fe6ac1d6df0acc37eb5a\"],\"quprs-wheel-smoke-macos-15-3.11-attempt-1\":[15587728774,\"f8e921f5ddca0b33cd066a3b112e0062df81a75060dcfac7f7e362f57651b12e\"],\"quprs-wheel-smoke-ubuntu-latest-3.11-attempt-1\":[15586972849,\"1a3bc5b7c7efe7f79db5532919b5819758ddff4eb6987983c46a8f9f89ee61a0\"],\"pytest-results-xml-macos-15-3.11-attempt-1\":[15585694205,\"7d37f13a71f16fb99000d0c464f47b4926487c93c990df754342ae307d0e1fd9\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.14-attempt-1\":[15587388461,\"409e2ba697811752cc4e75d67d8a865c608865966ea7da7384890c3d97c1135e\"],\"quprs-wheel-linkage-macos-15-attempt-1\":[15586623994,\"17963ff9770f94a2d23beb8581492f9deec9f6f2c31a19888d528ca148dc8aef\"],\"pytest-results-xml-macos-15-intel-3.12-attempt-1\":[15587301806,\"e4787e75a8520071c562f07107581f3bb08d5049f535063575324359ce66021f\"],\"quprs-crate-admission-attempt-1\":[15586866468,\"1973f89d8392ec96f8643c50ef6e92865aefc21b6a46da0a8db107f4072a585f\"],\"pytest-results-xml-ubuntu-24.04-arm-3.13-attempt-1\":[15586706801,\"bee3d1bdcd8c6bd35bda493dd004ff716ad3677e988e8d0a571972179b893c15\"],\"pytest-results-xml-macos-15-intel-3.11-attempt-1\":[15587731427,\"4fbe37723d7ad7016ded022ef935f3372116b4c82c7a0cc077ea06fc54dd079e\"],\"all-builds-dist-sdist-attempt-1\":[15587012861,\"d0e79167f322290b7619b01094252f90ad1054d4f01d5377f50bce16d6abde3c\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.12-attempt-1\":[15587373539,\"7c09ac80c9d7b4d31848aa612753f07c956d40f3e9c6b3fe1bbf783017a244e8\"],\"quprs-registry-notice-payload-attempt-1\":[15587541806,\"9c2b3f3bbfbb3484a4f69eb4da858751092083e8141ffe0b3de51a44eca2b6fb\"],\"quprs-wheel-smoke-ubuntu-24.04-arm-3.11-attempt-1\":[15587433516,\"8da67bc29829fcd412f630d665292103177b85dd5656b1c11631aac6e487fa70\"],\"pytest-results-xml-macos-15-intel-3.13-attempt-1\":[15587128022,\"38f6ef7cae964803d75ac9d2c061493d335e043102cb493c19741bfc1a5fc091\"],\"pytest-results-xml-macos-15-3.12-attempt-1\":[15588080758,\"477543b031fa478849d6fe67801ee7ced4a5b72b4507c7b89eeb0f6e2b932a5e\"],\"quprs-wheel-linkage-ubuntu-latest-attempt-1\":[15588085651,\"b4a8208e33110d33a18f311061f2366019987d803420cfb20e48694985af0693\"],\"quprs-sdist-smoke-macos-15-3.12-attempt-1\":[15587827875,\"2be0066c518294075253a696b852ca4c2c23d276ed5af047780d8f100b395f70\"],\"pytest-results-xml-ubuntu-latest-3.13-attempt-1\":[15585523551,\"aecc1bd246062bb09672c5c2a954b900293a499bbd3a827675727159c7f2f33e\"],\"quprs-wheel-smoke-ubuntu-latest-3.12-attempt-1\":[15586977389,\"15f80130df686e10d2a103e91a0a17e6989ab4872da0a11ed0b825fbf49c5395\"],\"pytest-results-xml-ubuntu-24.04-arm-3.14-attempt-1\":[15587700778,\"11fb7653f7869f58a66d826b154349a23db5049b1b3926fec5db257e1ee48a75\"],\"quprs-wheel-smoke-macos-15-intel-3.11-attempt-1\":[15587403275,\"94734decf7c66f63a3cfb71c79f699b431e210f3964ced19a1962e3cca99b4a7\"],\"quprs-wheel-smoke-macos-15-3.14-attempt-1\":[15588410914,\"3319f6598c853853d8a346ff7eed15acad5670cf36d014c6875093f5082d5d08\"],\"quprs-release-recipe-attempt-1\":[15586294007,\"1b55d86bf694db5ee02e162ee87daa8eba96f71179b4ee48d681d9b864f3dbb3\"],\"all-builds-dist-wheels-ubuntu-latest-attempt-1\":[15586683112,\"1df9857dc52ad12c32ccd5f650b8453f271f9732256290b16ed4ce151928efc4\"]}")
POLICIES=json.loads("{\"browser\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46845990523,\"run_attempt\":1,\"workflow_id\":425159997,\"workflow_path\":\".github/workflows/website-deploy.yml\",\"event\":\"push\",\"head_sha\":\"56ab39304403829b20e26dfa0ef045be57938f25\",\"required_jobs\":[\"Website / Publish Playground / Website / Browser WASM admission / core\",\"Website / Publish Playground / Website / Browser WASM admission / counter\",\"Website / Publish Playground / Website / Browser WASM admission / validate\"],\"artifacts\":[{\"id\":15586132609,\"name\":\"quprs-core\",\"zip_sha256\":\"75d9c6ea0bd9f0f28eba23920741c024244453f1e53f9f15e7f607cb84b1d646\",\"job\":\"Website / Publish Playground / Website / Browser WASM admission / core\",\"upload_step\":\"Retain browser core and toolchain evidence\"},{\"id\":15586177712,\"name\":\"quprs-gpmc\",\"zip_sha256\":\"78de5d425049e1ba670651dd4735233eabadd02051218a281732a21ae912c45a\",\"job\":\"Website / Publish Playground / Website / Browser WASM admission / counter\",\"upload_step\":\"Retain browser counter and toolchain evidence\"},{\"id\":15586158111,\"name\":\"browser-validation\",\"zip_sha256\":\"54a6219a77081e2d25e24992e8d17047b8f56b6d440c021bf39896ae274395fd\",\"job\":\"Website / Publish Playground / Website / Browser WASM admission / validate\",\"upload_step\":\"Retain browser validation evidence\"},{\"id\":15587476079,\"name\":\"tested-browser-site\",\"zip_sha256\":\"67293f47c90e42094c4512ee5032b833ec76091819c70c4b980e8138e4373c26\",\"job\":\"Website / Publish Playground / Website / Browser WASM admission / validate\",\"upload_step\":\"Run actions/upload-artifact@v4\"}]},\"relink\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46854095265,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"e707208198c53bdf05918dffb9939f8a676a8981\",\"required_jobs\":[\"Scoped v0.18.2 native MPFR relink (Linux x64)\"],\"artifacts\":[{\"id\":15591710026,\"name\":\"quprs-v0182-native-relink-witness\",\"zip_sha256\":\"344d6a436e1392a6d85dbf8943c6de7ba607176e868ae5b107caa54c95db0246\",\"job\":\"Scoped v0.18.2 native MPFR relink (Linux x64)\",\"upload_step\":\"Retain exact native relink witness\"}]},\"source\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46855811171,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"9286c30e30ce5cdbd552c5a3eda0a6f6953593dc\",\"required_jobs\":[\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\"],\"artifacts\":[{\"id\":15590916444,\"name\":\"quprs-v0182-versioned-source-only\",\"zip_sha256\":\"ffcb48244f503fd3c197d41c413be0f9fd7743c27fec361ad50e9a2c25b4f80b\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain source-only candidate\"},{\"id\":15590168348,\"name\":\"quprs-v0182-versioned-binding\",\"zip_sha256\":\"4ba40918b67fd28e183a0a5971a594898348ac3a4aa0f13544913bb5f48f8357\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain notice-only wheel binding\"},{\"id\":15591950568,\"name\":\"quprs-v0182-browser-byte-replay\",\"zip_sha256\":\"40a331b9971634a8a89b9cae40aefaf9746b24a7b36e4cd0c4e9815b265cae2d\",\"job\":\"Exact v0.18.2 source, notices and Browser byte replay (no release builds)\",\"upload_step\":\"Retain Browser byte replay\"}]},\"recipient\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46857278760,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"04bfe6469f9ee8a02e89bd705cf67d8720a0b27d\",\"required_jobs\":[\"Final bound wheel CP312 (linux-arm64)\",\"Final bound wheel CP312 (linux-x64)\",\"Final bound wheel CP312 (macos-arm64)\",\"Final bound wheel CP312 (macos-intel)\",\"Offline source and Browser target graph (no release builds)\",\"Stage immutable v0.18.2 release request candidate\"],\"artifacts\":[{\"id\":15590882957,\"name\":\"quprs-v0182-release-request-candidate\",\"zip_sha256\":\"424573b6e16d6b82954ec5522659ceedc7e1179b032eddbf01c64a492776406f\",\"job\":\"Stage immutable v0.18.2 release request candidate\",\"upload_step\":\"Retain non-authorizing request candidate\"},{\"id\":15591976902,\"name\":\"quprs-v0182-offline-source-browser-replay\",\"zip_sha256\":\"3416a65fc744ab468dd816e2c031c0c2981854ece214001a4302b93514c9be22\",\"job\":\"Offline source and Browser target graph (no release builds)\",\"upload_step\":\"Retain exact offline source and Browser replay\"},{\"id\":15591941523,\"name\":\"quprs-v0182-bound-smoke-macos-arm64\",\"zip_sha256\":\"edcea80c3036866a46ac38bb9479a8cd7a682f1ccadae1178aa7eb4918199a86\",\"job\":\"Final bound wheel CP312 (macos-arm64)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15590199581,\"name\":\"quprs-v0182-bound-smoke-linux-arm64\",\"zip_sha256\":\"be9e9df2d144c216fa8e22923aa762398eea2c6ba77b35de11e5aa3fdc8e7f27\",\"job\":\"Final bound wheel CP312 (linux-arm64)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15592041402,\"name\":\"quprs-v0182-bound-smoke-macos-intel\",\"zip_sha256\":\"d4a9f6e97cb237d470fb0910349cab9e986daaaa0b8f40e78c6a73f40fba60c2\",\"job\":\"Final bound wheel CP312 (macos-intel)\",\"upload_step\":\"Retain notice-bound install receipt\"},{\"id\":15591442356,\"name\":\"quprs-v0182-bound-smoke-linux-x64\",\"zip_sha256\":\"caa1371813a6271d439503d335139bfadffa60350a88238774a91ac147570934\",\"job\":\"Final bound wheel CP312 (linux-x64)\",\"upload_step\":\"Retain notice-bound install receipt\"}]},\"final\":{\"repository\":\"PhysicsQoo/QuPRS\",\"repository_id\":1000013052,\"run_id\":46858557530,\"run_attempt\":1,\"workflow_id\":392827852,\"workflow_path\":\".github/workflows/fixed-host-solver-validation.yml\",\"event\":\"push\",\"head_sha\":\"430d10d4339581e7f8c05f379bb3b583589d5f13\",\"required_jobs\":[\"Assemble exact v0.18.2 final delivery (no release builds)\"],\"artifacts\":[{\"id\":15592336741,\"name\":\"quprs-v0182-final-delivery-candidate\",\"zip_sha256\":\"6b72ae42330cf3eefed98f50cecedd73e04d9a0451423f5102d1dcacc2886362\",\"job\":\"Assemble exact v0.18.2 final delivery (no release builds)\",\"upload_step\":\"Retain exact non-authorizing final delivery candidate\"}]}}")
SCOPES=json.loads("{\"relink\":{\"head_sha\":\"e707208198c53bdf05918dffb9939f8a676a8981\",\"tree_sha\":\"a9aeedfd532682d6c89ee0e491c1be413b8a1b80\",\"blobs\":{\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\",\".github/workflows/fixed-host-solver-validation.yml\":\"9cd6182725e1be3d2a411c4123af560603e526c6\"}},\"source\":{\"head_sha\":\"9286c30e30ce5cdbd552c5a3eda0a6f6953593dc\",\"tree_sha\":\"782fd27886a4587deb2d594ebabb227ba7769ced\",\"blobs\":{\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\",\".github/workflows/fixed-host-solver-validation.yml\":\"f2f57335edcdef857aef9cc6a443a87c09c6ea5d\",\"scripts/stage_v0182_source_assembly.py\":\"319a85dedf6e29394b4709927c4fb88062665a65\"}},\"recipient\":{\"head_sha\":\"04bfe6469f9ee8a02e89bd705cf67d8720a0b27d\",\"tree_sha\":\"85f15cc88ee87f6bcbfa1bb9906c07da14d61248\",\"blobs\":{\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\",\".github/workflows/fixed-host-solver-validation.yml\":\"af0518589f0dc3683d9080d6cc00ff2b72ed0636\",\"scripts/stage_v0182_source_assembly.py\":\"319a85dedf6e29394b4709927c4fb88062665a65\",\"scripts/prepare_browser_core_vendor.py\":\"7b20289c750cbd42997b89510ddc5d6d90c1e4a6\",\"scripts/prepare_external_relink_sources.py\":\"1829803136dd83a1d86585fa8033c30e7628ee7a\",\"scripts/replay_v0182_delivery.py\":\"3a83d48b516a13a2b4fe601fe72fbb901280a4f5\"}},\"final\":{\"head_sha\":\"430d10d4339581e7f8c05f379bb3b583589d5f13\",\"tree_sha\":\"45e6e4d3cb1ecd2a990dcebba9b6b0d099edfcdb\",\"blobs\":{\"scripts/verify_native_relink.py\":\"6f9c306b4b70127b784f4c62015bbfd91ac787f5\",\".github/workflows/fixed-host-solver-validation.yml\":\"f3f8ea5ce79898362c2a8d7c43f6a0a17bd2c28c\",\"scripts/stage_v0182_source_assembly.py\":\"319a85dedf6e29394b4709927c4fb88062665a65\",\"scripts/prepare_browser_core_vendor.py\":\"7b20289c750cbd42997b89510ddc5d6d90c1e4a6\",\"scripts/prepare_external_relink_sources.py\":\"1829803136dd83a1d86585fa8033c30e7628ee7a\",\"scripts/replay_v0182_delivery.py\":\"3a83d48b516a13a2b4fe601fe72fbb901280a4f5\",\"scripts/stage_v0182_final_delivery.py\":\"7b2595d0671b294f2eaee3173a00f4b1e2cca2d0\"}}}")
FINAL_WHEELS={"linux-x64":"fc587896a9ebf259f0cd59105254f11ea0a5af1c32a8cc417d9e13bf62fc5133","linux-arm64":"d1d0e1409d51a3b8ecc3fd2ce6050a8d2d4518ffd9c4aa776613cc3687c6303b","macos-intel":"c07ca96bc7e32d7ab725f1e96feb7a486d94f37c7b0ef7c436def48ae6fdf3ee","macos-arm64":"6a8fa87305dcd581be1e67dfd75b2a7936c6c3045fbecedd5d7cdc49bbd35dc9"}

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
    policies={"source":POLICIES["source"],"final":POLICIES["final"],"ready":ready,**{k:v for k,v in POLICIES.items() if k not in ("source","final")}};scopes={}
    require(POLICIES["browser"]["head_sha"]==HEAD and POLICIES["browser"]["workflow_path"]==".github/workflows/website-deploy.yml","exact engineering Browser policy")
    br=api.json("repos/PhysicsQoo/QuPRS/actions/runs/"+str(POLICIES["browser"]["run_id"]))
    require(br["head_branch"]=="dev" and br["head_sha"]==HEAD and br["event"]=="push","exact dev Browser producer")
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
        for aid,size,h in ((15590916444,216108486,"ffcb48244f503fd3c197d41c413be0f9fd7743c27fec361ad50e9a2c25b4f80b"),(15592336741,144921083,"6b72ae42330cf3eefed98f50cecedd73e04d9a0451423f5102d1dcacc2886362")):
            if any(row["id"]==aid for row in receipts[label]["artifacts"]):
                p=acquired[label]/f"{aid}.zip"
                with p.open("rb") as f:actual=hashlib.file_digest(f,"sha256").hexdigest()
                require(p.stat().st_size==size and actual==h,"independent exact ZIP readback")
                print("INDEPENDENT_EXACT_ZIP_READBACK_PASS",aid,size,actual,flush=True)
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
           request={**pin("recipient",15590882957),"sha256":"c8954908099bcf519f9c587c606755e791c113100b82da466731fa64c91df896"},
           delivery={**pin("final",15592336741),"sha256":"1c408b4f28c4482b6aa8cfba3a2af2f4c4ef37e4aa7e032044c6aa23462cbacd",
                     "guide_sha256":"b189980c08df2c0fdbb1846255dab8d07fc03601916e6d192fc1390c014bbcc0",
                     "browser_sha256":"86591198ba4dc01d8c3515feeff8ca65ee719e36d8f55c7f3a29a08fa66da043","browser_source_revision":HEAD,
                     "external_relink_delta_sha256":"b463118c61a1ce3b6246a839e2fb65472134b1ad99958daf5068fd5ea003e506"},
           input_runs=dict(binding=46855811171,source=46855811171,relink=46854095265,sdist=46845999924),
           crate={**pin("ready",native["crate"]["artifact_id"]),"sha256":native["crate"]["sha256"],"rust_toolchain":native["crate"]["rust_toolchain"]},
           source_delivery_url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-only-candidate.tar.gz",
           source_guide_url="https://github.com/PhysicsQoo/QuPRS/releases/download/source-v0.18.2/quprs-v0.18.2-source-delivery.zip")
    with tempfile.TemporaryDirectory(prefix="quprs-exact-admission-") as tmp:
        tmp=Path(tmp);stage=tmp/"stage"
        r,request_raw=read_request(a,tmp,return_raw=True,archive_reader=archive)
        require(r["revision"]==r["dev_revision"]==HEAD and r["engineering_tree"]==TREE and r["producer_run"]==READY["run_id"] and r["final_smoke_run"]==46857278760 and r["native_relink_run"]==46854095265 and r["source_relink_run"]==46855811171,"request identities")
        for key,label,aid in [("binding","source",15590168348),("source","source",15590916444),("relink","relink",15591710026),("sdist","ready",15587012861)]:
            p=pin(label,aid);require(r["inputs"][key]=={k:p[k] for k in ("artifact_id","zip_sha256")},"request input "+key)
        require(r["source_archive"]["sha256"]=="7283f6dfa226d931becf77ea80d35dcdc9334227cc9b40196fc314745279d7cd","source hash")
        collect_inputs(a,r,stage,tmp,archive_reader=archive)
        (stage/"source/release-request.json").write_bytes(request_raw)
        with archive(pin("source",15590168348),tmp,"binding") as z:binding=load(z.read("versioned-binding.json"))
        transitions=verify_ready_binding(r,native,acquired["ready"],receipts["ready"],stage,binding)
        require(len(transitions)==4,"four notice transitions")
        with archive(pin("recipient",15591976902),tmp,"offline") as z:
            raw=z.read("offline-source-browser-replay.json");off=load(raw)
            require(sha(raw)==r["offline_source_browser_receipt_sha256"] and off["status"]=="V0182_OFFLINE_SOURCE_AND_BROWSER_TARGET_PASS" and off["source_revision"]==HEAD and off["engineering_tree"]==TREE and off["source_archive_sha256"]==r["source_archive"]["sha256"] and off["native_source_sha256"]==native["source"]["sha256"] and off["crate"]["sha256"]==native["crate"]["sha256"],"offline replay")
        smokes={"linux-x64":15591442356,"linux-arm64":15590199581,"macos-intel":15592041402,"macos-arm64":15591941523}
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
        with archive(pin("browser",15587476079),tmp,"tested-browser") as z:tested=entries(z)
        final=check_site((stage/"source"/d["browser"]["name"]).read_bytes(),d)
        require(set(tested)<=set(final) and {n for n,b in tested.items() if b!=final[n]}=={"NOTICE.md"} and final["NOTICE.md"].startswith(tested["NOTICE.md"]),"tested browser mutation")
        wasm={n:sha(b) for n,b in tested.items() if n.endswith(".wasm")}
        require(wasm==d["browser"]["wasm"] and len(wasm)==4,"tested WASM")
        with archive(pin("browser",15586158111),tmp,"browser-validation") as z:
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
