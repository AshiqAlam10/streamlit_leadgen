// ----------------------
// All DOM Ready Logic
// ----------------------
document.addEventListener('DOMContentLoaded', () => {

    // ----------------------
    // Carousel Functionality
    // ----------------------
    const wrapper = document.getElementById('carouselWrapper'); // Carousel container
    const slides = document.querySelectorAll('.carousel-slide'); // All slides inside the carousel

    if (wrapper && slides.length > 0) {
        const totalSlides = slides.length;
        let currentIndex = 0;

        // Set total width of the carousel wrapper
        wrapper.style.width = `${totalSlides * 100}%`;

        // Set equal width to each slide
        slides.forEach(slide => {
            slide.style.width = `${100 / totalSlides}%`;
        });

        // Function to move carousel to a specific slide
        function showSlide(index) {
            wrapper.style.transform = `translateX(-${index * (100 / totalSlides)}%)`;
        }

        // Automatically switch to the next slide every 4 seconds
        function nextSlide() {
            currentIndex = (currentIndex + 1) % totalSlides;
            showSlide(currentIndex);
        }

        setInterval(nextSlide, 4000); // Start autoplay
    }

    // ----------------------
    // Newsletter Form Submission
    // ----------------------
    const newsletterForm = document.getElementById('newsletterForm');

    if (newsletterForm) {
        newsletterForm.addEventListener('submit', function (e) {
            e.preventDefault(); // Prevent form from refreshing page
            alert('Thank you for subscribing to our newsletter!');
            this.reset(); // Clear form fields
        });
    }

    // ----------------------
    // Stat Number Counter on Scroll
    // ----------------------
    const statNumbers = document.querySelectorAll('.stat-number');
    let statsStarted = false;

    function animateStats() {
        const section = document.querySelector('.stats-section');
        if (!section) return;

        const sectionTop = section.getBoundingClientRect().top;
        const windowHeight = window.innerHeight;

        if (sectionTop < windowHeight && !statsStarted) {
            statNumbers.forEach(stat => {
                const suffix = stat.getAttribute('data-suffix') || '+';
                const target = parseInt(stat.getAttribute('data-target'));
                const duration = 2000; // Total time in ms
                const startTime = performance.now();

                function updateCount(currentTime) {
                    const elapsed = currentTime - startTime;
                    const progress = Math.min(elapsed / duration, 1);
                    const value = Math.floor(progress * target);

                    stat.innerText = value + suffix;

                    if (progress < 1) {
                        requestAnimationFrame(updateCount);
                    } else {
                        stat.innerText = target + suffix;
                    }
                }

                requestAnimationFrame(updateCount);
            });

            statsStarted = true;
        }
    }

    window.addEventListener('scroll', animateStats);



    // Animate Product Cards on Scroll with Delay
    // Animate Product Cards on Scroll with Delay — FIXED
    // Animate Product Cards on Scroll with Delay — FIXED
    const productCards = document.querySelectorAll('.product-card');

    const cardObserver = new IntersectionObserver((entries, observer) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const card = entry.target;
                const index = [...productCards].indexOf(card);

                // Add .visible class with staggered delay
                setTimeout(() => {
                    card.classList.add('visible');
                }, index * 150); // change delay as needed

                observer.unobserve(card); // Run once per card
            }
        });
    }, {
        threshold: 0.3
    });

    // Start observing each card individually
    productCards.forEach(card => {
        cardObserver.observe(card);
    });


    // ----------------------
    // Animate Feature Cards on Scroll (with custom sequence)
    // ----------------------
    // Animate Feature Cards on Scroll (with custom sequence)
    const featureCards = document.querySelectorAll('.feature-card');
    const featuresSection = document.querySelector('.features-section');

    const featureObserver = new IntersectionObserver((entries, observer) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                const order = [3, 0, 2, 1];

                order.forEach((i, index) => {
                    const card = featureCards[i];
                    const directionClass = (index % 2 === 0) ? 'fly-left' : 'fly-right';

                    setTimeout(() => {
                        card.classList.add(directionClass);

                        // 👇 Remove the animation class after it's done (0.9s + buffer)
                        setTimeout(() => {
                            card.classList.remove(directionClass);
                            card.style.opacity = "1"; // ensure it's fully visible
                            card.style.transform = "none"; // reset transform to avoid conflict
                        }, 1000); // match your animation duration
                    }, index * 400);
                });

                observer.unobserve(entry.target);
            }
        });
    }, { threshold: 0.2 });

    if (featuresSection) {
        featureObserver.observe(featuresSection);
    }

    const testimonialCards = document.querySelectorAll('.testimonial-card');

    const testimonialObserver = new IntersectionObserver(entries => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('visible');
                testimonialObserver.unobserve(entry.target); // Animate only once
            }
        });
    }, {
        threshold: 0.1
    });

    testimonialCards.forEach(card => {
        testimonialObserver.observe(card);
    });
    // ----------------------
    // Animate Carousel Caption Text (.center-caption)
    // ----------------------
    const captionObserver = new IntersectionObserver((entries) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('animate'); // Triggers CSS animation
            }
        });
    }, {
        threshold: 0.3,
        rootMargin: '0px 0px -50px 0px'
    });

    document.querySelectorAll('.center-caption').forEach(caption => {
        captionObserver.observe(caption);
    });

});
