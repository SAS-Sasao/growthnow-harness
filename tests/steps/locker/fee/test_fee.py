"""貸しロッカーの料金のシナリオを、起動したアプリに外から問い合わせて確かめる。"""
from pytest_bdd import parsers, scenarios, then, when

scenarios("locker/fee.feature")


@when(parsers.parse("{hours:d} 時間預けた料金を問い合わせる"), target_fixture="reply")
def ask(outside, hours):
    return outside.http("GET", f"/fee?hours={hours}")


@then(parsers.parse("料金は {yen:d} 円になる"))
def see(reply, yen):
    assert reply.status == 200, reply.text
    assert reply.json()["fee"] == yen
