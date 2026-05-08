from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User


def index(request):
    """Home - redirect to login or dashboard."""
    if request.user.is_authenticated:
        return redirect('/dashboard/')
    return redirect('/login/')


def login_view(request):
    """Login page - form POST for traditional auth."""
    if request.user.is_authenticated:
        return redirect('/dashboard/')
    error = None
    registered = request.GET.get('registered')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        if username and password:
            user = authenticate(request, username=username, password=password)
            if user:
                auth_login(request, user)
                return redirect('/dashboard/')
        error = 'Invalid username or password.'
    return render(request, 'login.html', {'error': error, 'registered': registered})


def register_view(request):
    """Register page - form POST."""
    if request.user.is_authenticated:
        return redirect('/dashboard/')
    error = None
    username = request.POST.get('username', '').strip() if request.method == 'POST' else ''
    email = request.POST.get('email', '').strip() if request.method == 'POST' else ''
    if request.method == 'POST':
        password = request.POST.get('password', '')
        if not username or not password:
            error = 'Username and password are required.'
        elif User.objects.filter(username=username).exists():
            error = 'Username already exists.'
        else:
            User.objects.create_user(username=username, password=password, email=email)
            return redirect('/login/?registered=1')
    return render(request, 'register.html', {'error': error, 'username': username, 'email': email})


@login_required(login_url='/login/')
def dashboard_view(request):
    """Dashboard - requires login."""
    return render(request, 'dashboard.html', {'user': request.user})


@login_required(login_url='/login/')
def profile_view(request):
    """User profile page."""
    return render(request, 'profile.html', {'user': request.user})


def logout_view(request):
    """Logout and redirect to login."""
    auth_logout(request)
    return redirect('/login/')
