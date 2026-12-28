from typing import Annotated

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.auth import (
    SESSION_COOKIE,
    SESSION_LIFETIME,
    AdminUser,
    check_password,
    end_session,
    start_session,
)
from app.database import DbSession
from app.pages import templates

router = APIRouter(
    prefix="/admin", include_in_schema=False, default_response_class=HTMLResponse
)


@router.get("")
def admin_home(request: Request, user: AdminUser):
    return templates.TemplateResponse(request, "admin/home.html", {"user": user})


@router.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(request, "admin/login.html")


@router.post("/login")
def login(
    request: Request,
    db: DbSession,
    email: Annotated[str, Form(max_length=254)],
    password: Annotated[str, Form(max_length=200)],
):
    user = check_password(db, email, password)
    if user is None:
        context = {"error": "Неверная почта или пароль", "email": email}
        return templates.TemplateResponse(
            request, "admin/login.html", context, status_code=401
        )

    # 303 turns POST into GET, so refreshing the page does not log in again.
    response = RedirectResponse("/admin", status_code=303)
    response.set_cookie(
        SESSION_COOKIE,
        start_session(db, user),
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/admin",
        httponly=True,  # JavaScript cannot read it
        secure=True,  # HTTPS only; browsers make an exception for localhost
        samesite="lax",  # not sent with forms from other sites (CSRF)
    )
    return response


@router.post("/logout")
def logout(request: Request, db: DbSession):
    end_session(db, request.cookies.get(SESSION_COOKIE, ""))
    response = RedirectResponse("/admin/login", status_code=303)
    response.delete_cookie(SESSION_COOKIE, path="/admin")
    return response
