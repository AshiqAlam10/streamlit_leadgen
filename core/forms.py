from django import forms
from .models import Reservation
from django.utils.timezone import now
from .models import Table

class ReservationForm(forms.ModelForm):
    class Meta:
        model = Reservation
        fields = ['customer_name', 'phone', 'date_time', 'table', 'status']  # ✅ ADD 'status'
        widgets = {
            'customer_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Customer Name'
            }),
            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'Phone Number'
            }),
            'date_time': forms.DateTimeInput(attrs={
                'type': 'datetime-local',
                'class': 'form-control',
                'min': now().strftime('%Y-%m-%dT%H:%M')
            }),
            'table': forms.Select(attrs={
                'class': 'form-select'
            }),
            'status': forms.Select(attrs={
                'class': 'form-select'
            }),
        }



class TableForm(forms.ModelForm):
    class Meta:
        model = Table
        fields = ['number', 'capacity']  # Removed 'is_reserved'
        widgets = {
            'number': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Table Number'
            }),
            'capacity': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'Seating Capacity'
            }),
        }
