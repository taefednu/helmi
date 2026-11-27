"""The built persona face for the glasses: GET /api/characters/built.png (F30 / S11')."""

import io
import json
from collections.abc import Callable

import pytest
from PIL import Image

from nod.agent.factory import load_parts
from nod.agent.spec import LAYERS
from tests.test_gateway import Env, pair
from tests.test_gateway import make_env as make_env

URL = "/api/characters/built.png"


def _parts() -> dict[str, str]:
    return {layer: keys[0] for layer, keys in load_parts().items()}


@pytest.mark.parametrize("size", [64, 96, 128])
def test_known_keys_give_a_greyscale_png_of_that_size(
    make_env: Callable[..., Env],
    size: int,
) -> None:
    world = make_env("live")
    auth = pair(world)
    parts = _parts()
    for given in (json.dumps(parts), ",".join(parts[layer] for layer in LAYERS)):
        r = world.client.get(URL, params={"parts": given, "size": size, "token": auth})
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        im = Image.open(io.BytesIO(r.content))
        assert im.size == (size, size) and im.mode == "L"
    dim = world.client.get(
        URL, params={"parts": json.dumps(parts), "size": size, "brightness": "dim", "token": auth}
    )
    assert max(Image.open(io.BytesIO(dim.content)).tobytes()) < max(im.tobytes())


def test_unknown_keys_sizes_and_a_missing_login_are_refused(
    make_env: Callable[..., Env],
) -> None:
    world = make_env("live")
    auth = pair(world)
    ok = json.dumps(_parts())

    def get(**q: object) -> int:
        q = {"parts": ok, "token": auth} | q
        return world.client.get(URL, params=q).status_code  # type: ignore[arg-type]

    assert get() == 200
    assert get(parts=json.dumps(_parts() | {"head": "../x"})) == 400
    assert get(parts=json.dumps(_parts() | {"head": "nope"})) == 400
    assert get(parts=json.dumps({"head": "round"})) == 400  # not a full set
    assert get(parts="a,b,c") == 400 and get(parts="{broken") == 400
    assert get(size=100) == 400 and get(brightness="x") == 400
    assert world.client.get(URL, params={"parts": ok}).status_code == 401
