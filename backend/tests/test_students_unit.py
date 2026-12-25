import pytest

from app.config import Settings
from app.models import User
from app.students import is_student_email, proven_email, sync_student
from tests.conftest import SECRET


def cfg(**kw):
    return Settings(jwt_secret=SECRET, **{"student_domains": "", "student_emails": "", **kw})


@pytest.mark.parametrize("email", ["a@mit.edu", "a@cs.mit.edu", "a@lums.edu.pk", "A@STUDENT.NUST.EDU.PK ", "a@ox.ac.uk", "a@u-tokyo.ac.jp"])
def test_school_addresses_qualify(email):
    assert is_student_email(email, cfg())


@pytest.mark.parametrize("email", [
    None, "", "a", "@mit.edu", "a@", "a@gmail.com", "a@company.com", "a@edu", "a@edu.pk", "a@ac.uk",
    "a@mit.edu.evil.com", "a@fakeedu.com", "a@school.edu.com", "a@mitedu", "a@mit.edu@evil.com", "a@.edu", "a@x..edu",
    "a b@mit.edu", "a@mit.edu\nx@evil.com", "a@mít.edu",
])
def test_everything_else_is_refused(email):
    assert not is_student_email(email, cfg())


def test_allowlists():
    s = cfg(student_domains=" myschool.org, @college.example ", student_emails="Me@Gmail.com")
    assert is_student_email("a@myschool.org", s) and is_student_email("a@mail.college.example", s)
    assert is_student_email("me@gmail.com", s) and not is_student_email("you@gmail.com", s)
    assert not is_student_email("a@notmyschool.org", s)


def test_free_mail_never_qualifies_by_domain():
    assert not is_student_email("a@gmail.com", cfg(student_domains="gmail.com"))


@pytest.mark.parametrize("amr,ok", [([{"method": "otp"}], True), ([{"method": "password"}, {"method": "magiclink"}], True),
                                    ([{"method": "email/signup"}], True), ([{"method": "password"}], False), ([], False), (None, False), (["otp"], False)])
def test_only_a_mailbox_sign_in_proves_the_address(amr, ok):
    assert (proven_email({"email": "a@mit.edu", "amr": amr}) == "a@mit.edu") is ok


def test_access_is_lost_when_the_address_stops_qualifying():
    u = User(id="u", is_student=False)
    assert sync_student(u, "a@mit.edu", cfg()) and u.is_student and u.student_email == "a@mit.edu" and u.student_verified_at
    assert not sync_student(u, "a@mit.edu", cfg())  # unchanged: no write
    assert sync_student(u, "a@gmail.com", cfg()) and not u.is_student
    assert u.student_email is None and u.student_verified_at is None
